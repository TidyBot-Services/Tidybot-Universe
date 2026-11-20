"""Real-robot YOLO result contract, shared with the simulator oracle.

Positions are metres in the camera optical frame (x right, y down, z forward).
Only the call envelope adds provenance and annotation references.
"""
from __future__ import annotations
import base64
from dataclasses import asdict, dataclass, field
from io import BytesIO
from typing import Dict, List, Optional
import numpy as np


def result_to_dict(result):
    """JSON transport for decoded SDK arrays; never expand full float masks."""
    def wire(value):
        if isinstance(value, np.ndarray):
            buffer = BytesIO()
            np.savez_compressed(buffer, masks=value.astype(np.float32, copy=False))
            return {'encoding': 'npz', 'shape': list(value.shape),
                    'data': base64.b64encode(buffer.getvalue()).decode('ascii')}
        if isinstance(value, dict): return {k: wire(v) for k, v in value.items()}
        if isinstance(value, (list, tuple)): return [wire(v) for v in value]
        return value
    return wire(asdict(result))


@dataclass
class Detection:
    """A single detection result."""
    class_name: str
    confidence: float
    bbox: List[float]
    area: float = 0.0
    has_mask: bool = False
    mask: Optional[np.ndarray] = field(default=None, repr=False)
    mask_shape: Optional[List[int]] = None

    def __repr__(self) -> str:
        mask_str = f', mask={self.mask.shape}' if self.mask is not None else ''
        return f'Detection({self.class_name}: {self.confidence:.2f}, bbox={self.bbox}{mask_str})'

@dataclass
class SegmentationResult:
    """Result from YOLO segmentation."""
    detections: List[Detection]
    image_shape: tuple
    inference_time: float
    classes: List[str] = field(default_factory=list)
    total_masks: int = 0

    def __repr__(self) -> str:
        mask_str = f', {self.total_masks} masks' if self.total_masks else ''
        return f'SegmentationResult({len(self.detections)} detections{mask_str}, {self.inference_time:.2f}s)'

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

    def to_dict(self):
        return result_to_dict(self)

@dataclass
class Detection3D:
    """A detection with 3D position from depth projection.

    Extends Detection with camera-frame 3D coordinates computed by projecting
    the bbox center pixel through the depth image using camera intrinsics.

    Coordinate frame: camera optical frame.
        - Z = forward (depth, away from camera)
        - X = right (from camera's perspective)
        - Y = down
    Units: meters.

    Attributes:
        class_name: Detected object class
        confidence: Detection confidence 0.0-1.0
        bbox: [x1, y1, x2, y2] in pixels
        position_3d: [x, y, z] in meters in camera optical frame (NaN if depth invalid)
        depth_meters: Depth at bbox center in meters (NaN if invalid)
        pixel_center: [u, v] bbox center pixel coordinates
        area: Bounding box area in pixels
        has_mask: Whether a segmentation mask is available
        mask: Per-pixel segmentation mask (H, W) float32, or None
    """
    class_name: str
    confidence: float
    bbox: List[float]
    position_3d: List[float]
    depth_meters: float
    pixel_center: List[int]
    area: float = 0.0
    has_mask: bool = False
    mask: Optional[np.ndarray] = field(default=None, repr=False)

    def __repr__(self) -> str:
        if np.isnan(self.depth_meters):
            pos = 'no depth'
        else:
            pos = f'[{self.position_3d[0]:.2f}, {self.position_3d[1]:.2f}, {self.position_3d[2]:.2f}]m'
        mask_str = ', mask' if self.mask is not None else ''
        return f'Detection3D({self.class_name}: {self.confidence:.2f}, {pos}{mask_str})'

@dataclass
class SegmentationResult3D:
    """Result from YOLO segmentation with 3D positions.

    Example:
        result = yolo.segment_camera_3d("person")
        for det in result.detections:
            print(f"{det.class_name} at {det.position_3d}")
    """
    detections: List[Detection3D]
    image_shape: tuple
    inference_time: float
    intrinsics: Dict
    total_masks: int = 0

    def __repr__(self) -> str:
        valid = sum((1 for d in self.detections if not np.isnan(d.depth_meters)))
        mask_str = f', {self.total_masks} masks' if self.total_masks else ''
        return f'SegmentationResult3D({len(self.detections)} detections, {valid} with depth{mask_str})'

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

    def to_dict(self):
        return result_to_dict(self)

class Yolo:
    """Bound service; the backend enforces mode, provenance and camera access."""
    def __init__(self, backend):
        self.backend = backend

    def segment_camera_3d(self, text_prompt, camera_id=None, confidence=0.3,
                          save_visualization=True, depth_region_size=5, mask_format="npz"):
        return self.backend.segment_camera_3d(text_prompt, camera_id, confidence,
            save_visualization, depth_region_size, mask_format)

    def segment_camera(self, text_prompt, camera_id=None, confidence=0.3,
                       save_visualization=True, mask_format="none"):
        return self.backend.segment_camera(text_prompt, camera_id, confidence,
            save_visualization, mask_format)

    def to_world(self, detection, camera_id):
        return self.backend.to_world(detection, camera_id)


class CalibratedRobotExtrinsics:
    """Hardware contract: optical-to-world 4x4 extrinsic at capture time.

    A hardware implementation must use its calibrated extrinsics and robot
    kinematics for wrist cameras. Never substitute simulator extrinsics.
    """
    def to_world(self, detection, camera_id):
        raise NotImplementedError('Real robot requires calibrated camera extrinsics')
