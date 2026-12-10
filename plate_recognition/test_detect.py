import unittest
from unittest.mock import Mock

from registration import registration_details


class RegistrationTests(unittest.TestCase):
    def test_region_fields_for_state_and_bharat_registrations(self):
        self.assertEqual(
            registration_details("MH05 AZ 0425"),
            {"state": "Maharashtra", "rto_code": "MH05", "rto": "Kalyan"},
        )
        self.assertEqual(
            registration_details("UP84 AE 9889"),
            {"state": "Uttar Pradesh", "rto_code": "UP84", "rto": None},
        )
        for plate in (None, "24 BH 0425 A"):
            self.assertEqual(
                registration_details(plate),
                {"state": None, "rto_code": None, "rto": None},
            )


class DetectorTests(unittest.TestCase):
    def setUp(self):
        try:
            import numpy as np
            from detect import PlateDetector
        except ModuleNotFoundError as exc:
            if exc.name in {"numpy", "cv2", "onnxruntime"}:
                self.skipTest("Requires the standalone ONNX environment")
            raise
        self.np = np
        self.detector = PlateDetector.__new__(PlateDetector)
        self.detector.size, self.detector.name, self.detector.road_scene = (
            640,
            "images",
            False,
        )

    def test_letterbox_restores_pixels_and_filters_outside_boxes(self):
        detector, np = self.detector, self.np
        detector.model = Mock()
        detector.model.run.return_value = [
            np.array(
                [
                    [
                        0,
                        32,
                        208,
                        160,
                        272,
                        0,
                        0.95,
                    ],  # pixels (40, 60) to (200, 140) on the source
                    [0, 10, 12, 50, 40, 0, 0.99],  # entirely inside the top padding
                    [0, 32, 208, 160, 272, 0, 0.25],
                ]
            )
        ]
        image = np.zeros((400, 800, 3), np.uint8)
        self.assertEqual(detector.detect(image, 0.55), [((40, 60, 200, 140), 0.95)])

    def test_road_views_restore_offsets_and_merge_repeated_detections(self):
        detector = self.detector
        detector.road_scene = True
        # The same plate appears in both overlapping views and the full frame.
        span = max(800, int(self.np.ceil(0.56 * 1600)))
        offset = 1600 - span
        detector._detect_view = Mock(
            side_effect=[
                [((800, 40, 850, 70), 0.8)],
                [((800, 40, 850, 70), 0.9), ((span - 10, 40, span, 70), 0.75)],
                [
                    ((800 - offset, 40, 850 - offset, 70), 0.85),
                    ((400, 10, 480, 50), 0.7),
                ],
            ]
        )
        result = detector.detect(self.np.zeros((800, 1600, 3), self.np.uint8), 0.55)
        self.assertEqual(
            result,
            [((800, 40, 850, 70), 0.9), ((offset + 400, 10, offset + 480, 50), 0.7)],
        )
