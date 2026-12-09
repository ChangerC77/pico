"""Keep the PICO menu in the caller's terminal and run its jobs in GNOME Terminal tabs."""

import os
import select
import shutil
import signal
import socket
import subprocess
import sys
from dataclasses import dataclass
from pathlib import Path
from tempfile import TemporaryDirectory

from recording_files import select_recording

MENU_LABELS = {
    "1": "修改ROS_DOMAIN_ID",
    "2": "发布位姿",
    "3": "输出左手位姿",
    "4": "输出右手位姿",
    "5": "可视化",
    "6": "保存数据",
    "7": "数据采集",
    "8": "回放位姿",
    "9": "检查数据",
    "0": "退出程序",
}
MENU = "\n".join(f"{number}  {label}" for number, label in MENU_LABELS.items())

PUBLISHER = "pico-controller-ros2"
RECORDER = "pico-data-collection"
POSE_VIEWS = {
    "3": "/pico/left_handle/relative_pose",
    "4": "/pico/right_handle/relative_pose",
}
PROGRAM_CHOICES = ("2", *POSE_VIEWS, "5", "6")


def domain_id(value):
    if value.isascii() and value.isdigit() and len(value) <= 3 and int(value) <= 232:
        return str(int(value))
    raise ValueError("域 ID 必须是 0 到 232 的整数。")


def set_domain(value, path, *, next_session=False):
    if not next_session:
        os.environ["ROS_DOMAIN_ID"] = value
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        with TemporaryDirectory(dir=path.parent) as temp:
            pending = Path(temp) / path.name
            pending.write_text(value + "\n", encoding="ascii")
            pending.replace(path)
    except OSError as error:
        print(f"无法保存域 ID 到 {path}：{error}", file=sys.stderr)
        return
    print(f"已保存 ROS_DOMAIN_ID={value}。", flush=True)
    if next_session:
        print("本次会话已有 ROS 节点在运行。选 0 保存退出后，重新启动即可切换到新域。")


def change_domain(tabs, path):
    while True:
        answer = input("请输入新的域 ID（0–232，回车返回菜单）：").strip()
        if not answer:
            return
        try:
            value = domain_id(answer)
        except ValueError as error:
            print(error)
            continue
        active = any(tab.choice in PROGRAM_CHOICES for tab in tabs)
        set_domain(value, path, next_session=active and value != os.environ.get("ROS_DOMAIN_ID", "0"))
        return


@dataclass
class Tab:
    choice: str
    process_fd: int
    service: str
    screen: str

    def running(self):
        return not select.select([self.process_fd], [], [], 0)[0]

    def send_signal(self, sig):
        try:
            signal.pidfd_send_signal(self.process_fd, sig)
        except ProcessLookupError:
            pass


def run_in_tab(fd, command):
    # GNOME Terminal owns this process. Register it before exec so the menu can
    # stop this exact process even if the tab closes and the OS reuses its PID.
    with socket.socket(fileno=fd) as control:
        info = (str(os.getpid()), os.environ["GNOME_TERMINAL_SERVICE"], os.environ["GNOME_TERMINAL_SCREEN"])
        control.sendall(" ".join(info).encode())
        if control.recv(1) != b"1":
            return
    os.execv(command[0], command)


def open_tab(tabs, choice, program, title, args):
    executable = Path(os.environ["CONDA_PREFIX"]) / "bin" / program
    if not os.access(executable, os.X_OK):
        raise FileNotFoundError(f"缺少可执行程序 {executable}")

    env = os.environ.copy()
    for tab in tabs:
        if tab.running():
            # Anchor to our own window even if another terminal has gained focus.
            env.update(GNOME_TERMINAL_SERVICE=tab.service, GNOME_TERMINAL_SCREEN=tab.screen)
            placement = "--tab"
            break
    else:
        placement = "--window"

    parent, child = socket.socketpair(type=socket.SOCK_SEQPACKET)
    with parent, child:
        fd = child.fileno()
        # Ubuntu's gnome-terminal Python wrapper closes descriptors passed with --fd.
        terminal = shutil.which("gnome-terminal.real") or "gnome-terminal"
        subprocess.run([
            terminal, placement, "--title", title, "--working-directory", os.getcwd(),
            f"--fd={fd}", "--", sys.executable, str(Path(__file__).resolve()),
            "--run-in-tab", str(fd), str(executable), *args,
        ], pass_fds=(fd,), env=env, check=True)
        child.close()
        parent.settimeout(5)
        info = parent.recv(1024)
        if not info:
            raise RuntimeError(f"{title} 标签页未启动")
        pid, service, screen = info.decode().split()
        tabs.append(Tab(choice, os.pidfd_open(int(pid)), service, screen))
        parent.sendall(b"1")
    print(f"已打开标签页：{title}", flush=True)


def close_tabs(tabs):
    if tabs:
        print("正在停止程序并保存采集数据…", flush=True)
    for tab in tabs:
        tab.send_signal(signal.SIGTERM)
    for tab in tabs:
        if tab.choice == "2" and not select.select([tab.process_fd], [], [], 3)[0]:
            # The PICO SDK can block in close(). Only the publisher has a time limit.
            tab.send_signal(signal.SIGKILL)
        select.select([tab.process_fd], [], [])
        os.close(tab.process_fd)


def launch_program(tabs, choice, options):
    title = f"PICO {MENU_LABELS[choice]}"
    if choice == "2":
        open_tab(tabs, choice, PUBLISHER, title, options)
    elif choice in POSE_VIEWS:
        topic = POSE_VIEWS[choice]
        open_tab(tabs, choice, "/bin/bash", title, [
            "-c", 'source /opt/ros/humble/setup.bash && exec ros2 topic echo "$@"',
            "pico-pose", topic, "geometry_msgs/msg/PoseStamped",
            "--no-daemon", "--field", "pose", "--flow-style", *options,
        ])
    elif choice == "5":
        project_dir = Path(__file__).resolve().parent
        open_tab(tabs, choice, "/bin/bash", title, [
            "-c", 'source /opt/ros/humble/setup.bash && '
                  'export PYTHONPATH="$1${PYTHONPATH:+:$PYTHONPATH}" && shift && '
                  'exec /usr/bin/python3 -m ui.pose_viewer "$@"',
            "pico-viewer", str(project_dir), *options,
        ])
    elif choice == "6":
        open_tab(tabs, choice, RECORDER, title, options)
    elif choice == "8":
        script = Path(__file__).resolve().with_name("replay.py")
        if len(options) <= 1 and not (options and options[0].startswith("-")):
            path = select_recording(options[0] if options else None)
            if path is None:
                return
            title = f"{title} · {path.name}"
            options = [str(path)]
        open_tab(tabs, choice, "python", title, [str(script), *options])
    elif choice == "9":
        if not options:
            path = select_recording(action="检查")
            if path is None:
                return
            options = [str(path)]
        result = subprocess.run([Path(__file__).resolve().with_name("start.sh"), "9", *options])
        if result.returncode:
            print(f"数据检查返回退出码 {result.returncode}。", file=sys.stderr, flush=True)
        if sys.stdin.isatty():
            input("按回车返回主菜单。")


def main(args):
    override = None
    if args[:1] == ["--domain-id"]:
        try:
            override = domain_id(args[1] if len(args) > 1 else "")
        except ValueError as error:
            print(error, file=sys.stderr)
            return 2
        args = args[2:]
    if args and args[0] in ("-h", "--help"):
        print(MENU)
        return 0
    if args and args[0] not in MENU_LABELS:
        print(f"无效序号：{args[0]}\n{MENU}", file=sys.stderr)
        return 2

    choice = args[0] if args else None
    if choice == "0":
        return 0
    config = Path(os.environ.get("XDG_CONFIG_HOME") or Path.home() / ".config")
    domain_file = config / "pico_api" / socket.gethostname() / "ros_domain_id"
    if override is None:
        try:
            os.environ["ROS_DOMAIN_ID"] = domain_id(domain_file.read_text(encoding="ascii").strip())
        except FileNotFoundError:
            pass
        except (OSError, ValueError) as error:
            print(f"无法读取已保存的域 ID，将使用当前环境设置：{error}", file=sys.stderr)
    elif choice == "8":
        os.environ["ROS_DOMAIN_ID"] = override
    else:
        set_domain(override, domain_file)
    if choice is not None and choice != "8":
        print(f"当前 ROS_DOMAIN_ID={os.environ.get('ROS_DOMAIN_ID', '0')}", flush=True)

    tabs = []
    options = args[1:]
    try:
        while True:
            if choice is None:
                print(f"当前 ROS_DOMAIN_ID={os.environ.get('ROS_DOMAIN_ID', '0')}")
                print(MENU, flush=True)
                choice = input("请选择序号 [0-9]：").strip()
            if choice == "0":
                break
            if choice not in MENU_LABELS:
                print("请输入 0 到 9 之间的序号。", file=sys.stderr)
                choice = None
                continue
            for tab in tabs.copy():
                if not tab.running():
                    os.close(tab.process_fd)
                    tabs.remove(tab)
            if choice == "1":
                change_domain(tabs, domain_file)
                choice, options = None, []
                continue
            choices = PROGRAM_CHOICES if choice == "7" else (choice,)
            for number in choices:
                if choice == "7" and any(tab.choice == number for tab in tabs):
                    continue
                # As before, extra arguments to 7 configure the recorder.
                program_options = options if number == choice or number == "6" else []
                try:
                    launch_program(tabs, number, program_options)
                except (OSError, RuntimeError, subprocess.CalledProcessError) as error:
                    print(f"无法打开选项 {number} 的标签页：{error}", file=sys.stderr)
            choice, options = None, []
    except (EOFError, KeyboardInterrupt):
        pass
    finally:
        for sig in (signal.SIGINT, signal.SIGHUP, signal.SIGTERM):
            signal.signal(sig, signal.SIG_IGN)
        close_tabs(tabs)
    return 0


def exit_menu(signum, frame):
    raise SystemExit(128 + signum)


if __name__ == "__main__":
    if sys.argv[1:2] == ["--run-in-tab"]:
        run_in_tab(int(sys.argv[2]), sys.argv[3:])
    else:
        signal.signal(signal.SIGHUP, exit_menu)
        signal.signal(signal.SIGTERM, exit_menu)
        sys.exit(main(sys.argv[1:]))
