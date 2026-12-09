#!/usr/bin/env python3
from time import monotonic

import rclpy
from rclpy.executors import ExternalShutdownException
from rclpy.node import Node

from geometry_msgs.msg import PoseStamped
from sensor_msgs.msg import Joy

from pico_pose import PREVIOUS_FRAMES, TRACKING_FRAME, relative_pose, tracking_pose
from xr_client import XrClient


FACE_BUTTONS = {"left": ("X", "Y"), "right": ("A", "B")}


def pose_message(position, orientation, stamp, frame_id):
    msg = PoseStamped()
    msg.header.stamp = stamp
    msg.header.frame_id = frame_id
    p, q = msg.pose.position, msg.pose.orientation
    p.x, p.y, p.z = map(float, position)
    q.x, q.y, q.z, q.w = map(float, orientation)
    return msg


class PicoControllerNode(Node):
    def __init__(self):
        super().__init__("pico_controller_node")
        self.get_logger().info("正在初始化 XrClient SDK...")
        self.client = XrClient()
        self.last_device_stamp = None
        self.last_frame_at = monotonic()
        self.previous_poses = {}
        self.relative_pose_pubs = {}
        self.absolute_pose_pubs = {}
        self.joy_pubs = {}
        for side in FACE_BUTTONS:
            topic = f"pico/{side}_handle"
            self.relative_pose_pubs[side] = self.create_publisher(PoseStamped, f"{topic}/relative_pose", 10)
            self.absolute_pose_pubs[side] = self.create_publisher(PoseStamped, f"{topic}/absolute_pose", 10)
            self.joy_pubs[side] = self.create_publisher(Joy, f"{topic}/joy", 10)
        self.create_timer(1.0 / 60, self.timer_callback)
        self.get_logger().info("开始发布左右手柄的原始绝对位姿（absolute_pose）和相对上一帧的位姿（relative_pose）")

    def read_pose(self, device):
        try:
            raw_pose = tuple(self.client.get_pose_by_name(device))
            return raw_pose, tracking_pose(raw_pose)
        except Exception as error:
            self.get_logger().warning(f"{device} 位姿不可用：{error}", throttle_duration_sec=2.0)
            return None

    def read_joy(self, side, stamp):
        try:
            joy = Joy()
            joy.header.stamp = stamp
            joy.header.frame_id = f"pico_{side}_handle"
            joy.axes = [*self.client.get_joystick_state(side),
                        self.client.get_key_value_by_name(f"{side}_trigger"),
                        self.client.get_key_value_by_name(f"{side}_grip")]
            buttons = (*FACE_BUTTONS[side], f"{side}_menu_button", f"{side}_axis_click")
            joy.buttons = [int(self.client.get_button_state_by_name(button)) for button in buttons]
            return joy
        except Exception as error:
            self.get_logger().warning(f"{side} 手柄按键不可用：{error}", throttle_duration_sec=2.0)
            return None

    def timer_callback(self):
        # The SDK getters keep returning cached values after the headset disconnects.
        device_stamp = self.client.get_timestamp_ns()
        if device_stamp <= 0:
            self.previous_poses.clear()
        if device_stamp <= 0 or device_stamp == self.last_device_stamp:
            if monotonic() - self.last_frame_at >= 1.0:
                self.get_logger().warning(
                    "未收到新的 PICO 追踪帧，请检查连接以及 Tracking 页的 Controller 和 Send。",
                    throttle_duration_sec=5.0,
                )
            return

        stamp = self.get_clock().now().to_msg()
        controllers = {side: self.read_pose(f"{side}_controller") for side in FACE_BUTTONS}
        joys = {side: self.read_joy(side, stamp) for side in FACE_BUTTONS}
        # Discard this sample if a new SDK timestamp arrived between getters.
        if self.client.get_timestamp_ns() != device_stamp:
            return
        now = monotonic()
        if (self.last_device_stamp is not None and device_stamp < self.last_device_stamp
                or now - self.last_frame_at >= 1.0):
            self.previous_poses.clear()
        self.last_device_stamp = device_stamp
        self.last_frame_at = now
        for side, controller in controllers.items():
            if controller is None:
                self.previous_poses.pop(side, None)
            else:
                raw_pose, current = controller
                self.absolute_pose_pubs[side].publish(pose_message(raw_pose[:3], raw_pose[3:], stamp, TRACKING_FRAME))
                previous = self.previous_poses.get(side)
                if previous is not None:
                    delta, orientation = relative_pose(previous, current)
                    self.relative_pose_pubs[side].publish(pose_message(delta, orientation, stamp, PREVIOUS_FRAMES[side]))
                self.previous_poses[side] = current
            if joys[side] is not None:
                self.joy_pubs[side].publish(joys[side])

    def destroy_node(self):
        if self.context.ok():
            self.get_logger().info("正在关闭 XRoboToolkit SDK...")
        self.client.close()
        super().destroy_node()


def main(args=None):
    rclpy.init(args=args)
    node = PicoControllerNode()
    try:
        rclpy.spin(node)
    except (KeyboardInterrupt, ExternalShutdownException):
        pass
    finally:
        node.destroy_node()
        rclpy.try_shutdown()


if __name__ == '__main__':
    main()
