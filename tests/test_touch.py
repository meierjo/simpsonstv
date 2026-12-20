import os
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from touch_control import build_mapper, get_abs_info, menu_delay
from tv.state import StateStore
from tv.touch import (
    HoldDetector,
    MultiTouchTracker,
    ReleaseGestureDetector,
    ThreeFingerHoldDetector,
    TouchMapper,
    playback_action_for_gesture,
    toggle_treehouse_channel,
)
from tv.menu import (
    channel_at,
    page_after_swipe,
    page_for_channel,
    shutdown_at,
    shutdown_confirm_at,
    swipe_returns_to_playback,
)


class TouchTests(unittest.TestCase):
    def test_prototype_delay_overrides_are_optional_and_bounded(self):
        with patch.dict(os.environ, {}, clear=True):
            for name, default in (("TV_MENU_PAUSE_MS", 400), ("TV_MENU_PRELOAD_MS", 600)):
                self.assertEqual(menu_delay(name, default), default / 1000.0)
                os.environ[name] = "300"
                self.assertEqual(menu_delay(name, default), 0.3)
                for invalid in ("-1", "invalid", str(default + 1)):
                    os.environ[name] = invalid
                    self.assertEqual(menu_delay(name, default), default / 1000.0)

    def test_release_gesture_classifies_small_motion_as_tap(self):
        detector = ReleaseGestureDetector(tap_slop=24, swipe_distance=80)
        detector.update((100, 100), 1.0)
        gesture = detector.release((112, 108), 1.3)

        self.assertEqual(gesture.kind, "tap")
        self.assertAlmostEqual(gesture.duration, 0.3)
        self.assertEqual((gesture.delta_x, gesture.delta_y), (12, 8))

    def test_release_gesture_classifies_horizontal_swipes(self):
        detector = ReleaseGestureDetector(tap_slop=24, swipe_distance=80)
        detector.update((200, 200), 1.0)
        self.assertTrue(detector.hold_eligible)
        detector.update((90, 210), 1.4)
        self.assertFalse(detector.hold_eligible)
        gesture = detector.release((80, 212), 1.5)
        self.assertEqual(gesture.kind, "swipe-left")

        detector.update((80, 200), 2.0)
        gesture = detector.release((190, 190), 2.5)
        self.assertEqual(gesture.kind, "swipe-right")

    def test_release_gesture_rejects_vertical_or_ambiguous_motion(self):
        detector = ReleaseGestureDetector(tap_slop=24, swipe_distance=80)
        detector.update((100, 100), 1.0)
        gesture = detector.release((140, 210), 1.5)
        self.assertEqual(gesture.kind, "ignored")

    def test_old_evdev_axis_capabilities_are_supported(self):
        expected = SimpleNamespace(min=0, max=639)

        class OldInputDevice:
            def capabilities(self, absinfo=False):
                self.requested_absinfo = absinfo
                return {3: [(53, expected)]}

        device = OldInputDevice()
        ecodes = SimpleNamespace(EV_ABS=3)

        result = get_abs_info(device, 53, ecodes)

        self.assertIs(result, expected)
        self.assertTrue(device.requested_absinfo)

    def test_new_evdev_absinfo_method_is_supported(self):
        expected = SimpleNamespace(min=0, max=479)
        device = SimpleNamespace(absinfo=lambda code: expected)

        result = get_abs_info(device, 54, SimpleNamespace(EV_ABS=3))

        self.assertIs(result, expected)

    def test_hold_detector_remains_available_for_guarded_shutdown(self):
        detector = HoldDetector(hold_seconds=2.0)

        self.assertFalse(detector.update(1, 4.0))
        self.assertFalse(detector.update(1, 5.9))
        self.assertTrue(detector.update(1, 6.0))
        self.assertFalse(detector.update(1, 7.0))

    def test_three_finger_hold_triggers_once_until_release(self):
        detector = ThreeFingerHoldDetector(hold_seconds=2.0)

        self.assertFalse(detector.update(3, 10.0))
        self.assertFalse(detector.update(3, 11.9))
        self.assertTrue(detector.update(3, 12.0))
        self.assertFalse(detector.update(3, 13.0))
        self.assertFalse(detector.update(0, 13.1))
        self.assertFalse(detector.update(3, 20.0))
        self.assertTrue(detector.update(3, 22.0))

    def test_two_fingers_never_start_the_gesture(self):
        detector = ThreeFingerHoldDetector(hold_seconds=2.0)

        self.assertFalse(detector.update(2, 1.0))
        self.assertFalse(detector.update(2, 5.0))
        self.assertFalse(detector.update(3, 6.0))
        self.assertFalse(detector.update(3, 7.9))

    def test_channel_action_toggles_both_directions(self):
        with tempfile.TemporaryDirectory() as temporary_directory:
            store = StateStore(Path(temporary_directory) / "state.json")

            first = toggle_treehouse_channel(store)
            second = toggle_treehouse_channel(store)

            self.assertEqual(first, "treehouse-after-dark")
            self.assertEqual(second, "springfield-tv")

    def test_display_rotate_3_mapping(self):
        axes = SimpleNamespace(ABS_MT_POSITION_X=0, ABS_MT_POSITION_Y=1)
        device = SimpleNamespace(absinfo=lambda axis: SimpleNamespace(min=0, max=(639, 479)[axis]))
        mapper = build_mapper(device, axes)
        self.assertEqual(mapper.map(0, 479), (0, 0))
        self.assertEqual(mapper.map(639, 0), (639, 479))
        self.assertEqual(channel_at(mapper.map(365, 353)), "springfield-tv")
        self.assertEqual(channel_at(mapper.map(344, 120)), "treehouse-after-dark")
        self.assertTrue(shutdown_at(mapper.map(520, 240)))
        self.assertTrue(shutdown_confirm_at(mapper.map(320, 240)))
        detector = ReleaseGestureDetector()
        detector.update(mapper.map(320, 80), 0)
        self.assertEqual(detector.release(mapper.map(320, 400), 0.4).kind, "swipe-left")
        detector.update(mapper.map(320, 400), 1)
        self.assertEqual(detector.release(mapper.map(320, 80), 1.4).kind, "swipe-right")

    def test_portrait_touch_coordinates_rotate_to_landscape(self):
        mapper = TouchMapper(0, 479, 0, 639, width=640, height=480, rotation=90)

        self.assertEqual(mapper.map(479, 0), (0, 0))
        self.assertEqual(mapper.map(0, 639), (639, 479))

    def test_real_goodix_samples_map_to_the_touched_cards(self):
        mapper = TouchMapper(0, 639, 0, 479, width=640, height=480, rotation=90)

        left_tap = mapper.map(274, 126)
        right_tap = mapper.map(295, 359)

        self.assertEqual(channel_at(left_tap), "springfield-tv")
        self.assertEqual(channel_at(right_tap), "treehouse-after-dark")

    def test_channel_cards_have_large_hit_areas(self):
        self.assertEqual(channel_at((150, 200)), "springfield-tv")
        self.assertEqual(channel_at((480, 200)), "treehouse-after-dark")
        self.assertIsNone(channel_at((320, 450)))

    def test_special_channel_page_has_three_touch_targets(self):
        self.assertEqual(channel_at((100, 200), page=1), "holiday-special")
        self.assertEqual(channel_at((320, 200), page=1), "sideshow-bob")
        self.assertEqual(channel_at((530, 200), page=1), "krusty-classics")
        self.assertIsNone(channel_at((320, 425), page=1))

    def test_swipes_move_between_bounded_menu_pages(self):
        self.assertEqual(page_after_swipe(0, "swipe-left"), 1)
        self.assertEqual(page_after_swipe(1, "swipe-left"), 1)
        self.assertEqual(page_after_swipe(1, "swipe-right"), 0)
        self.assertEqual(page_for_channel("krusty-classics"), 1)
        self.assertTrue(swipe_returns_to_playback(0, "swipe-right"))
        self.assertFalse(swipe_returns_to_playback(1, "swipe-right"))
        self.assertFalse(swipe_returns_to_playback(0, "swipe-left"))

    def test_playback_and_tuner_follow_left_left_right_right_sequence(self):
        self.assertEqual(
            playback_action_for_gesture("tap"), "show-now-playing"
        )
        self.assertEqual(playback_action_for_gesture("swipe-left"), "open-menu")
        self.assertIsNone(playback_action_for_gesture("swipe-right"))

        page = 0
        page = page_after_swipe(page, "swipe-left")
        self.assertEqual(page, 1)
        page = page_after_swipe(page, "swipe-right")
        self.assertEqual(page, 0)
        self.assertTrue(swipe_returns_to_playback(page, "swipe-right"))

    def test_shutdown_card_is_separate_from_channel_cards(self):
        self.assertTrue(shutdown_at((320, 425)))
        self.assertTrue(shutdown_at((75, 365)))
        self.assertTrue(shutdown_at((565, 440)))
        self.assertTrue(shutdown_at((65, 425)))
        self.assertFalse(shutdown_at((5, 425)))
        self.assertFalse(shutdown_at((320, 350)))
        self.assertFalse(shutdown_at((320, 475)))
        self.assertFalse(shutdown_at((150, 200)))
        self.assertIsNone(channel_at((320, 425)))

    def test_shutdown_confirmation_has_a_separate_large_target(self):
        self.assertTrue(shutdown_confirm_at((320, 260)))
        self.assertFalse(shutdown_confirm_at((320, 100)))
        self.assertFalse(shutdown_confirm_at((320, 200)))
        self.assertTrue(shutdown_confirm_at((550, 360)))
        self.assertFalse(shutdown_confirm_at((20, 260)))

    def test_touch_tracker_retains_release_position(self):
        tracker = MultiTouchTracker()
        tracker.select_slot(0)
        tracker.set_tracking_id(12)
        tracker.set_x(100)
        tracker.set_y(200)

        tracker.set_tracking_id(-1)

        self.assertEqual(tracker.active_count, 0)
        self.assertEqual(tracker.take_released_position(), (100, 200))
        self.assertIsNone(tracker.take_released_position())

    def test_touch_tracker_exposes_active_position_for_shutdown_hold(self):
        tracker = MultiTouchTracker()
        tracker.set_tracking_id(44)
        tracker.set_x(250)
        tracker.set_y(400)

        self.assertEqual(tracker.primary_position, (250, 400))


if __name__ == "__main__":
    unittest.main()

