"""Exercise a stationary installation over its real ROS topics, with no GUI."""
import json
import secrets
import time


def main():
    import rclpy
    from std_msgs.msg import String

    rclpy.init()
    node = rclpy.create_node("buddy_stationary_check")
    pub = node.create_publisher(String, "/buddy/input", 12)
    state, events = {}, []
    token = "check-" + secrets.token_hex(5)
    sequence = 0
    last_beat = 0.0
    session = None

    def remember(msg):
        state.clear()
        state.update(json.loads(msg.data))

    node.create_subscription(String, "/buddy/state", remember, 1)
    node.create_subscription(String, "/buddy/events", lambda msg: events.append(json.loads(msg.data)), 20)

    def send(action, value=None):
        nonlocal sequence
        sequence += 1
        envelope = {"v": 1, "session": session, "source": token, "seq": sequence,
                    "stamp": time.monotonic(), "payload": {"action": action, "value": value}}
        pub.publish(String(data=json.dumps(envelope)))

    def wait_for(condition, label, timeout=8):
        nonlocal last_beat
        end = time.monotonic() + timeout
        while time.monotonic() < end:
            rclpy.spin_once(node, timeout_sec=0.025)
            if session:
                if state.get("session") != session or state.get("motion_requested") is not False:
                    raise RuntimeError("Core restarted or motion is configured. Relaunch stationary.")
                if time.monotonic() - last_beat > 0.12:
                    send("operator")
                    last_beat = time.monotonic()
            if condition():
                print("PASS", label)
                return
        raise RuntimeError("Timed out checking " + label)

    def event(kind, key, value):
        return any(row.get("session") == session and row.get("type") == kind
                   and row.get("payload", {}).get(key) == value for row in events)

    try:
        wait_for(lambda: bool(state.get("session")) and pub.get_subscription_count() > 0,
                 "ROS core publishes state and subscribes to controls")
        if state.get("motion_requested") is not False:
            raise RuntimeError("This check requires BUDDY_MOTION=0.")
        session = state["session"]
        send("operator")
        send("story", "forest")
        wait_for(lambda: state.get("story_source") in ("local", "generated") and event("story", "theme", "forest"),
                 "forest story completed and appeared on the event topic")
        send("game", "simon")
        wait_for(lambda: state.get("game") == "simon" and state.get("phase") == "invite", "Simon Says invitation")
        send("gesture", "thumb")
        wait_for(lambda: state.get("game") == "simon" and state.get("points") == 1, "one response scored once")
        send("stop")
        wait_for(lambda: state.get("game") == "" and state.get("safety", {}).get("enabled") is False,
                 "stop cleared the game and wheels stayed disabled")
    finally:
        if session and state.get("session") == session and state.get("motion_requested") is False:
            send("stop")
        node.destroy_node()
        if rclpy.ok():
            rclpy.shutdown()


if __name__ == "__main__":
    main()
