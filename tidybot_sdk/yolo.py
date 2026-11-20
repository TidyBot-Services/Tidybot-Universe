"""YOLO camera interface shared by oracle and calibrated hardware backends.

Positions use the camera OPTICAL frame: x right, y down, z forward, metres.
Provenance and annotation references belong to the call envelope, not detections.
"""
from dataclasses import asdict, dataclass
from typing import Any


@dataclass
class Detection:
    class_name: str
    confidence: float
    bbox: list[float]
    mask: Any = None


@dataclass
class Detection3D(Detection):
    position_3d: list[float] | None = None
    depth_meters: float | None = None


@dataclass
class SegmentationResult:
    detections: list[Detection]

    def get_by_class(self, class_name):
        return [d for d in self.detections if d.class_name == class_name]

    @property
    def class_names(self):
        return list(dict.fromkeys(d.class_name for d in self.detections))

    def to_dict(self):
        return asdict(self)


@dataclass
class SegmentationResult3D(SegmentationResult):
    detections: list[Detection3D]

    def get_closest(self, class_name=None):
        rows = self.detections if class_name is None else self.get_by_class(class_name)
        return min(rows, key=lambda d: d.depth_meters) if rows else None


class Yolo:
    """Bound service; the backend enforces mode, provenance and camera access."""
    def __init__(self, backend):
        self.backend = backend

    def segment_camera_3d(self, text_prompt, camera_id=None, confidence=0.3, **kwargs):
        return self.backend.segment_camera_3d(text_prompt, camera_id, confidence, **kwargs)

    def segment_camera(self, text_prompt, camera_id=None, confidence=0.3, **kwargs):
        return self.backend.segment_camera(text_prompt, camera_id, confidence, **kwargs)

    def to_world(self, detection, camera_id):
        return self.backend.to_world(detection, camera_id)


class CalibratedRobotExtrinsics:
    """Hardware contract: optical-to-world 4x4 extrinsic at capture time.

    A hardware implementation must use its calibrated extrinsics and robot
    kinematics for wrist cameras. Never substitute simulator extrinsics.
    """
    def to_world(self, detection, camera_id):
        raise NotImplementedError('Real robot requires calibrated camera extrinsics')
