"""
HRNet-W48 DeepFashion2 landmark service.

Primary path:
- MMPose inferencer with DeepFashion2 HRNet config + checkpoint.

Fallback path:
- Deterministic heuristic landmarks with low confidence.
"""

from __future__ import annotations

import logging
import os
from pathlib import Path
from typing import Any, Optional

import numpy as np
from PIL import Image

logger = logging.getLogger(__name__)


class HRNetDeepFashion2LandmarkService:
    def __init__(self):
        self.enabled = os.getenv("DEEPFASHION2_HRNET_ENABLED", "true").lower() == "true"
        self.config_path = os.getenv("DEEPFASHION2_HRNET_CONFIG", "").strip()
        self.checkpoint_path = os.getenv("DEEPFASHION2_HRNET_CHECKPOINT", "").strip()
        self.kpt_thr = float(os.getenv("DEEPFASHION2_KPT_THRESHOLD", "0.20"))
        self.allow_cpu_fallback = (
            os.getenv("DEEPFASHION2_HRNET_ALLOW_CPU_FALLBACK", "false").strip().lower() == "true"
        )
        self._inferencer = None
        self._init_attempted = False
        self._init_error: Optional[str] = None

    def detect(self, image: Image.Image, *, category_hint: Optional[str] = None) -> dict[str, Any]:
        if not self.enabled:
            return self._heuristic(image, category_hint, reason="disabled")

        inferencer = self._get_inferencer()
        if inferencer is None:
            return self._heuristic(image, category_hint, reason=self._init_error or "inferencer_unavailable")

        try:
            arr = np.array(image.convert("RGB"))
            predictions = self._run_mmpose(inferencer, arr)
            parsed = self._parse_predictions(predictions, arr.shape, category_hint=category_hint)
            if parsed and parsed.get("keypoints"):
                return parsed
            return self._heuristic(image, category_hint, reason="no_predictions")
        except Exception as e:
            logger.warning(f"HRNet DeepFashion2 inference failed: {e}")
            return self._heuristic(image, category_hint, reason="inference_failed")

    def _get_inferencer(self):
        if self._inferencer is not None:
            return self._inferencer
        if self._init_attempted:
            return None
        self._init_attempted = True
        if not self.config_path or not self.checkpoint_path:
            self._init_error = "missing_config_or_checkpoint"
            return None

        try:
            import torch
            from mmpose.apis import MMPoseInferencer
            config_path = self._resolve_path(self.config_path)
            checkpoint_path = self._resolve_path(self.checkpoint_path)
            requested_device = (os.getenv("DEEPFASHION2_HRNET_DEVICE", "mps") or "mps").strip().lower()
            if requested_device == "mps":
                try:
                    mps_built = bool(torch.backends.mps.is_built())
                    mps_available = bool(torch.backends.mps.is_available())
                except Exception:
                    mps_built = False
                    mps_available = False
                if mps_built and not mps_available and not self.allow_cpu_fallback:
                    self._init_error = (
                        "mps_unavailable_in_torch_runtime:"
                        f" torch={getattr(torch, '__version__', 'unknown')}; "
                        "backend built but unavailable. This is typically a PyTorch/MPS runtime issue "
                        "(not app config), even if sw_vers shows macOS >=14."
                    )
                    logger.warning(f"Unable to initialize MMPose HRNet inferencer: {self._init_error}")
                    return None
            devices = [requested_device]
            if requested_device == "mps" and self.allow_cpu_fallback:
                devices.append("cpu")

            last_error: Optional[Exception] = None
            for device in devices:
                try:
                    _old_load = torch.load

                    def _unsafe_load(*args, **kwargs):
                        kwargs["weights_only"] = False
                        return _old_load(*args, **kwargs)

                    torch.load = _unsafe_load
                    self._inferencer = MMPoseInferencer(
                        pose2d=str(config_path),
                        pose2d_weights=str(checkpoint_path),
                        device=device,
                    )
                    if device != requested_device:
                        logger.warning(
                            f"HRNet MMPose initialized on fallback device '{device}' (requested '{requested_device}')."
                        )
                    return self._inferencer
                except Exception as e:
                    last_error = e
                    msg = str(e)
                    if device == "mps" and "MPS backend is supported on MacOS 14.0+" in msg and self.allow_cpu_fallback:
                        logger.warning("MPS unsupported on this macOS version; retrying HRNet inferencer on CPU.")
                        continue
                    raise
                finally:
                    torch.load = _old_load

            if last_error is not None:
                raise last_error
            raise RuntimeError("Unknown MMPose initialization failure")
        except Exception as e:
            import traceback
            tb = traceback.format_exc()
            msg = str(e)
            if "numpy.dtype size changed" in msg:
                msg = (
                    "xtcocotools_numpy_abi_mismatch:"
                    " reinstall xtcocotools against current numpy "
                    "(pip install --force-reinstall --no-binary xtcocotools xtcocotools)"
                )
            self._init_error = f"mmpose_init_failed:{msg}"
            logger.warning(f"Unable to initialize MMPose HRNet inferencer: {msg}\nTraceback:\n{tb}")
            return None

    def _resolve_path(self, value: str) -> Path:
        p = Path(value)
        if p.is_absolute():
            return p
        # Resolve relative to backend root (parent of worker package).
        backend_root = Path(__file__).resolve().parents[1]
        candidate = backend_root / p
        if candidate.exists():
            return candidate
        return (Path.cwd() / p).resolve()

    def _run_mmpose(self, inferencer, image_array: np.ndarray) -> dict[str, Any]:
        """
        Supports mmpose inferencer output variations.
        """
        gen = inferencer(image_array, return_vis=False)
        result = next(gen)
        if not isinstance(result, dict):
            return {}
        return result

    def _parse_predictions(
        self,
        result: dict[str, Any],
        shape: tuple[int, int, int],
        *,
        category_hint: Optional[str] = None,
    ) -> dict[str, Any]:
        preds = result.get("predictions") or result.get("preds") or []
        if not isinstance(preds, list) or not preds:
            return {}

        # Some outputs are list[list[instances]].
        if preds and isinstance(preds[0], list):
            instances = preds[0]
        else:
            instances = preds
        if not instances:
            return {}

        inst = instances[0]
        keypoints = inst.get("keypoints") or inst.get("keypoint")
        scores = inst.get("keypoint_scores") or inst.get("keypoints_scores") or inst.get("scores")
        if keypoints is None:
            return {}

        kpts = np.array(keypoints, dtype=np.float32)
        if kpts.ndim == 3:
            kpts = kpts[0]
        if kpts.ndim != 2 or kpts.shape[1] < 2:
            return {}

        if scores is None:
            conf = np.ones((kpts.shape[0],), dtype=np.float32) * 0.45
        else:
            conf = np.array(scores, dtype=np.float32).flatten()
            if conf.shape[0] != kpts.shape[0]:
                conf = np.ones((kpts.shape[0],), dtype=np.float32) * 0.45

        valid = conf >= self.kpt_thr
        if not np.any(valid):
            valid = conf >= (self.kpt_thr * 0.5)
        if not np.any(valid):
            return {}

        xy = kpts[valid, :2]
        xmin = float(np.min(xy[:, 0]))
        ymin = float(np.min(xy[:, 1]))
        xmax = float(np.max(xy[:, 0]))
        ymax = float(np.max(xy[:, 1]))

        keypoint_dict = self._to_named_keypoints(kpts, conf, category_hint=category_hint)
        avg_conf = float(np.mean(conf[valid])) if np.any(valid) else 0.0

        return {
            "source": "hrnet_w48_deepfashion2",
            "bbox": [int(xmin), int(ymin), int(xmax), int(ymax)],
            "keypoints": keypoint_dict,
            "avg_confidence": round(avg_conf, 4),
            "num_keypoints": int(kpts.shape[0]),
        }

    def _to_named_keypoints(
        self,
        kpts: np.ndarray,
        conf: np.ndarray,
        *,
        category_hint: Optional[str] = None,
    ) -> dict[str, list[float]]:
        """
        Convert raw keypoints to stable names used by UI/fit pipeline.
        """
        points = []
        for i in range(kpts.shape[0]):
            x, y = float(kpts[i, 0]), float(kpts[i, 1])
            c = float(conf[i]) if i < conf.shape[0] else 0.0
            points.append((i, x, y, c))
        points = [p for p in points if p[3] >= self.kpt_thr * 0.6]
        if not points:
            return {}

        # Generic center and extremities.
        xs = [p[1] for p in points]
        ys = [p[2] for p in points]
        center_x = float(sum(xs) / len(xs))
        center_y = float(sum(ys) / len(ys))

        # Horizontal bands for pants landmarks.
        y_min, y_max = min(ys), max(ys)
        span = max(1.0, y_max - y_min)
        top_band = y_min + (span * 0.30)
        mid_band = y_min + (span * 0.58)
        low_band = y_min + (span * 0.88)

        top = [p for p in points if p[2] <= top_band]
        mid = [p for p in points if top_band < p[2] <= mid_band]
        low = [p for p in points if p[2] >= low_band]

        def lr(cands):
            if not cands:
                return None, None
            left = min(cands, key=lambda p: p[1])
            right = max(cands, key=lambda p: p[1])
            return left, right

        wl, wr = lr(top or points)
        hl, hr = lr(mid or points)
        hem_l, hem_r = lr(low or points)

        out: dict[str, list[float]] = {
            "center": [center_x, center_y, 1.0],
        }
        if wl:
            out["waist_left"] = [wl[1], wl[2], wl[3]]
        if wr:
            out["waist_right"] = [wr[1], wr[2], wr[3]]
        if hl:
            out["hip_left"] = [hl[1], hl[2], hl[3]]
        if hr:
            out["hip_right"] = [hr[1], hr[2], hr[3]]
        if hem_l:
            out["hem_left"] = [hem_l[1], hem_l[2], hem_l[3]]
        if hem_r:
            out["hem_right"] = [hem_r[1], hem_r[2], hem_r[3]]
        return out

    def _heuristic(self, image: Image.Image, category_hint: Optional[str], reason: str) -> dict[str, Any]:
        arr = np.array(image.convert("RGB"))
        h, w = arr.shape[:2]
        xmin, ymin, xmax, ymax = int(w * 0.18), int(h * 0.08), int(w * 0.82), int(h * 0.94)
        return {
            "source": f"heuristic_fallback:{reason}",
            "bbox": [xmin, ymin, xmax, ymax],
            "avg_confidence": 0.34,
            "num_keypoints": 6,
            "keypoints": {
                "waist_left": [float(xmin + (xmax - xmin) * 0.18), float(ymin + (ymax - ymin) * 0.22), 0.34],
                "waist_right": [float(xmin + (xmax - xmin) * 0.82), float(ymin + (ymax - ymin) * 0.22), 0.34],
                "hip_left": [float(xmin + (xmax - xmin) * 0.14), float(ymin + (ymax - ymin) * 0.45), 0.33],
                "hip_right": [float(xmin + (xmax - xmin) * 0.86), float(ymin + (ymax - ymin) * 0.45), 0.33],
                "hem_left": [float(xmin + (xmax - xmin) * 0.20), float(ymin + (ymax - ymin) * 0.92), 0.32],
                "hem_right": [float(xmin + (xmax - xmin) * 0.80), float(ymin + (ymax - ymin) * 0.92), 0.32],
            },
            "category_hint": category_hint,
        }
