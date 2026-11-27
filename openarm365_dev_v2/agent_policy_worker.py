"""Standalone policy worker mounted inside bubblewrap; no repository imports.

The parent sends reviewed source over stdin and owns every SDK operation.
A dedicated inherited descriptor carries RPC. stdout and stderr are authored streams.
"""

from __future__ import annotations

import base64
from io import BytesIO
import json
import math
import os
import resource
import sys
import types


OPERATIONS = {
    "sensors": {"get_observation"},
    "yolo": {"segment_camera_3d", "segment_camera", "to_world"},
    "left_arm": {"move_delta"},
    "right_arm": {"move_delta"},
    "left_gripper": {"open", "close"},
    "right_gripper": {"open", "close"},
    "bimanual": {"move_joints"},
    "base": {"move_delta"},
}


# Pure mask helpers use only the trusted read-only NumPy dependency mount.
# Keep BLAS within the policy process's existing 512 MiB address-space limit.
os.environ['OPENBLAS_NUM_THREADS'] = '1'
os.environ['OMP_NUM_THREADS'] = '1'
PROTOCOL = None

def send(value):
    PROTOCOL.write(json.dumps(value, separators=(",", ":"), allow_nan=False) + "\n")
    PROTOCOL.flush()


class _FieldAccess:
    """11-27: also read fields as value["name"] (and .get/.keys/in), the way the docs say every return value is read.
    Detections were attribute-only objects, so detection["class_name"] raised TypeError (4 Franka practices)."""
    def __getitem__(self, key):
        if not isinstance(key, str) or key.startswith('_') or key not in vars(self):
            raise KeyError(key)
        return vars(self)[key]

    def __contains__(self, key):
        return isinstance(key, str) and not key.startswith('_') and key in vars(self)

    def get(self, key, default=None):
        return self[key] if key in self else default

    def keys(self):
        return [k for k in vars(self) if not k.startswith('_')]


class DetectionValue(_FieldAccess):
    def __init__(self, value):
        for key, item in value.items():
            if key == 'mask' and item is not None:
                with np.load(BytesIO(base64.b64decode(item['data'])), allow_pickle=False) as archive:
                    item = archive['masks'].astype(np.float32, copy=False)
            setattr(self, key, item)

    def to_dict(self):
        # to_world needs optical coordinates, never a potentially large mask.
        return {k: v for k, v in vars(self).items() if k != 'mask'}


class SegmentationValue(_FieldAccess):
    def __init__(self, envelope):
        for key in ('source', 'provider', 'camera_id', 'annotated_frame'):
            setattr(self, key, envelope[key])
        result = envelope['result']
        for key in ('image_shape', 'inference_time', 'classes', 'intrinsics', 'total_masks'):
            if key in result: setattr(self, key, tuple(result[key]) if key == 'image_shape' else result[key])
        self.detections = [DetectionValue(row) for row in result['detections']]

    def get_by_class(self, class_name: str) -> List[Detection]:
        """Get all detections of a specific class.

            Args:
                class_name: Class name to filter by

            Returns:
                List of Detection objects matching the class name

            Example:
                cups = result.get_by_class("cup")
            """
        return [d for d in self.detections if d.class_name == class_name]

    @property
    def class_names(self) -> List[str]:
        """Get unique class names found.

            Returns:
                List of unique class names

            Example:
                print(result.class_names)  # ['cup', 'bottle']
            """
        return list(set((d.class_name for d in self.detections)))

    def get_masks(self) -> List[np.ndarray]:
        """Return all detection masks (skipping detections without masks).

            Returns:
                List of (H, W) float32 mask arrays

            Example:
                masks = result.get_masks()
                print(f"Got {len(masks)} masks")
            """
        return [d.mask for d in self.detections if d.mask is not None]

    def get_mask_for(self, class_name: str) -> Optional[np.ndarray]:
        """Return the mask for the first detection matching class_name.

            Args:
                class_name: Class name to get mask for

            Returns:
                (H, W) float32 mask array, or None if no mask found

            Example:
                cup_mask = result.get_mask_for("cup")
                if cup_mask is not None:
                    pixels = (cup_mask > 0.5).sum()
            """
        for d in self.detections:
            if d.class_name == class_name and d.mask is not None:
                return d.mask
        return None

    def get_combined_mask(self, threshold: float=0.5) -> Optional[np.ndarray]:
        """Return union of all masks as a single binary mask.

            Takes the element-wise max of all detection masks, then thresholds.

            Args:
                threshold: Confidence threshold for binarization (default: 0.5)

            Returns:
                (H, W) uint8 binary mask, or None if no masks available

            Example:
                binary = result.get_combined_mask()
                if binary is not None:
                    print(f"Object pixels: {binary.sum()}")
            """
        masks = self.get_masks()
        if not masks:
            return None
        combined = np.zeros_like(masks[0], dtype=np.float32)
        for m in masks:
            combined = np.maximum(combined, m)
        return (combined > threshold).astype(np.uint8)


class SegmentationValue3D(SegmentationValue):
    def get_by_class(self, class_name: str) -> List[Detection3D]:
        """Get all detections of a specific class.

            Args:
                class_name: Class name to filter by

            Returns:
                List of Detection3D objects matching the class name
            """
        return [d for d in self.detections if d.class_name == class_name]

    @property
    def class_names(self) -> List[str]:
        """Get unique class names found."""
        return list(set((d.class_name for d in self.detections)))

    def get_closest(self, class_name: Optional[str]=None) -> Optional[Detection3D]:
        """Get the closest detection (smallest depth).

            Args:
                class_name: Optional class filter

            Returns:
                Closest Detection3D, or None if no valid detections
            """
        candidates = self.detections
        if class_name:
            candidates = [d for d in candidates if d.class_name == class_name]
        valid = [d for d in candidates if not np.isnan(d.depth_meters)]
        if not valid:
            return None
        return min(valid, key=lambda d: d.depth_meters)

    def get_masks(self) -> List[np.ndarray]:
        """Return all detection masks (skipping detections without masks)."""
        return [d.mask for d in self.detections if d.mask is not None]

    def get_mask_for(self, class_name: str) -> Optional[np.ndarray]:
        """Return the mask for the first detection matching class_name."""
        for d in self.detections:
            if d.class_name == class_name and d.mask is not None:
                return d.mask
        return None

    def get_combined_mask(self, threshold: float=0.5) -> Optional[np.ndarray]:
        """Return union of all masks as a single binary mask (uint8)."""
        masks = self.get_masks()
        if not masks:
            return None
        combined = np.zeros_like(masks[0], dtype=np.float32)
        for m in masks:
            combined = np.maximum(combined, m)
        return (combined > threshold).astype(np.uint8)

class Proxy:
    def __init__(self, group, operations=None):
        self.group = group
        self.operations = OPERATIONS[group] if operations is None else operations

    def __getattr__(self, operation):
        if operation not in self.operations:
            raise AttributeError(operation)

        def call(*args, **kwargs):
            if operation=='move_to':
                def wire(v):return repr(v) if type(v) is float and not math.isfinite(v) else v
                args=tuple(wire(v) for v in args);kwargs={k:wire(v) for k,v in kwargs.items()}
            if self.group == 'yolo' and operation == 'to_world':
                args = tuple(v.to_dict() if isinstance(v, DetectionValue) else v for v in args)
                kwargs = {k: v.to_dict() if isinstance(v, DetectionValue) else v for k, v in kwargs.items()}
            # 11-26 (user: the replay's step list should read like the code): the work/main.py lines on the stack,
            # innermost first, so each recorded step can point at the line (and the calls around it) that made it.
            lines, frame = [], sys._getframe(1)
            while frame is not None and len(lines) < 12:
                if frame.f_code.co_filename == "work/main.py":
                    lines.append(frame.f_lineno)
                frame = frame.f_back
            send(
                {
                    "kind": "call",
                    "group": self.group,
                    "operation": operation,
                    "args": args,
                    "kwargs": kwargs,
                    "lines": lines,
                }
            )
            response = json.loads(sys.stdin.readline())
            if response.get("ok") is not True:
                raise RuntimeError(str(response.get("error", "SDK RPC failed")))
            value = response.get("value")
            if self.group == 'yolo' and operation.startswith('segment_camera'):
                return SegmentationValue3D(value) if operation == 'segment_camera_3d' else SegmentationValue(value)
            return value

        return call


def main():
    # Hard limits remain in force even if authored code escapes Python's AST
    # gate. The outer namespace removes network and host workspace access.
    # This argument is chosen by the parent from the approved camera config,
    # before any policy source is received. It cannot be raised by policy code.
    global PROTOCOL, np
    if len(sys.argv) != 4:
        raise ValueError('trusted SDK dependency directory required')
    sys.path.insert(0, sys.argv[3])
    import numpy as np
    PROTOCOL = os.fdopen(int(sys.argv[2]), "w", buffering=1)
    memory_limit_mb = int(sys.argv[1])
    if len(sys.argv) != 4 or memory_limit_mb not in (512, 2048):
        raise ValueError("unsupported policy memory limit")
    resource.setrlimit(resource.RLIMIT_CPU, (30, 30))
    memory_limit = memory_limit_mb * 1024 * 1024
    resource.setrlimit(resource.RLIMIT_AS, (memory_limit, memory_limit))
    resource.setrlimit(resource.RLIMIT_FSIZE, (16 * 1024 * 1024, 16 * 1024 * 1024))
    request = json.loads(sys.stdin.readline())
    file_limit_bytes = request.get('file_limit_bytes', 16 * 1024 * 1024)
    if type(file_limit_bytes) is not int or file_limit_bytes not in (1024 * 1024, 16 * 1024 * 1024):
        raise ValueError('policy file size limit')
    resource.setrlimit(resource.RLIMIT_FSIZE, (file_limit_bytes, file_limit_bytes))
    code = request["code"]
    context = request["context"]
    groups = request.get('groups')
    allowed = {g:set(ops) for g,ops in (OPERATIONS if groups is None else groups).items()}
    if request.get('fixture_profile') == 'r5-fixture-20261031':
        allowed['sensors'] = OPERATIONS['sensors'] | {'find_fixtures'}
        for group in ('left_gripper','right_gripper'):allowed[group] = OPERATIONS[group] | {'move_to'}
    module = types.ModuleType("robot_sdk")
    for group in allowed:
        setattr(module, group, Proxy(group, allowed[group]))

    full = request.get("python_full") is True  # 11-27 (owner): ordinary Python, set by the parent per run

    def safe_import(name, globals=None, locals=None, fromlist=(), level=0):
        if name == "robot_sdk" and level == 0:
            return module
        if name == "math" and level == 0:
            # Only reachable for runs with python_extras ON: the validator rejects `math` imports otherwise.
            import math
            return math
        if full and level == 0 and name in ("numpy", "json"):
            # 11-27 python_full: the validator allows exactly these modules (files and C libraries stay denied).
            import json
            return np if name == "numpy" else json
        raise ImportError("policy imports are restricted to robot_sdk")

    def policy_print(*args, **kwargs):
        print(*args, **kwargs)

    builtins = {
        "AttributeError": AttributeError,
        "Exception": Exception,
        "RuntimeError": RuntimeError,
        "TimeoutError": TimeoutError,
        "abs": abs,
        "all": all,
        "any": any,
        "bool": bool,
        "dict": dict,
        "enumerate": enumerate,
        "float": float,
        "hasattr": hasattr,
        "int": int,
        "len": len,
        "list": list,
        "max": max,
        "min": min,
        "print": policy_print,
        "range": range,
        "round": round,
        "sorted": sorted,
        "str": str,
        "sum": sum,
        "tuple": tuple,
        "zip": zip,
        "__import__": safe_import,
    }
    # 11-27 python_full: the rest of the everyday builtins. Still absent: eval, exec, compile, open, getattr,
    # setattr, globals, locals, vars, input, breakpoint, type, object, memoryview (dev_agent_source_rules reads
    # both literals, so the docs and the unknown-name check list exactly these).
    full_builtins = {
        "ArithmeticError": ArithmeticError,
        "AssertionError": AssertionError,
        "IndexError": IndexError,
        "KeyError": KeyError,
        "LookupError": LookupError,
        "NotImplementedError": NotImplementedError,
        "StopIteration": StopIteration,
        "TypeError": TypeError,
        "ValueError": ValueError,
        "ZeroDivisionError": ZeroDivisionError,
        "callable": callable,
        "chr": chr,
        "divmod": divmod,
        "filter": filter,
        "format": format,
        "frozenset": frozenset,
        "isinstance": isinstance,
        "iter": iter,
        "map": map,
        "next": next,
        "ord": ord,
        "pow": pow,
        "repr": repr,
        "reversed": reversed,
        "set": set,
        "slice": slice,
    }
    if full:
        builtins.update(full_builtins)
    try:
        namespace = {"__builtins__": builtins, "context": context, "stderr": sys.stderr}
        exec(compile(code, "work/main.py", "exec"), namespace, namespace)
        send({"kind": "done"})
        return 0
    except BaseException as exc:
        import traceback
        for frame in traceback.extract_tb(exc.__traceback__):
            if frame.filename == 'work/main.py':
                print(f'  File "work/main.py", line {frame.lineno}', file=sys.stderr)
        print(f'{type(exc).__name__}: {exc}', file=sys.stderr)
        send({"kind": "error", "error": f"{type(exc).__name__}: {exc}"})
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
