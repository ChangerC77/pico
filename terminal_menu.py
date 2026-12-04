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

from recording_files import select_recording

MENU = """1  新标签页：发布左右手柄追踪位姿、帧间增量和按键
2  新标签页：实时输出左手柄相对上一帧的位姿增量
3  新标签页：实时输出右手柄相对上一帧的位姿增量
4  三维可视化：在同一追踪坐标系中显示左右手柄
5  新标签页：将双手帧间增量和追踪位姿录入 data/（右手柄 A 开始，B 停止保存）
6  一键启动 1–5：发布、左手输出、右手输出、三维可视化、HDF5 采集
7  选择 data/ 中的录制文件，回放左右手柄位姿
0  保存并关闭本次打开的所有程序和标签页，退出菜单"""

PUBLISHER = "pico-controller-ros2"
RECORDER = "pico-data-collection"
POSE_VIEWS = {
    "2": ("PICO 左手柄位姿", "/pico/left_handle/pose"),
    "3": ("PICO 右手柄位姿", "/pico/right_handle/pose"),
}
PROGRAM_CHOICES = ("1", *POSE_VIEWS, "4", "5")
VALID_CHOICES = ("0", *PROGRAM_CHOICES, "6", "7")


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
        if tab.choice == "1" and not select.select([tab.process_fd], [], [], 3)[0]:
            # The PICO SDK can block in close(). Only the publisher has a time limit.
            tab.send_signal(signal.SIGKILL)
        select.select([tab.process_fd], [], [])
        os.close(tab.process_fd)


def launch_program(tabs, choice, options):
    if choice == "1":
        open_tab(tabs, choice, PUBLISHER, "PICO 手柄发布", options)
    elif choice in POSE_VIEWS:
        title, topic = POSE_VIEWS[choice]
        open_tab(tabs, choice, "/bin/bash", title, [
            "-c", 'source /opt/ros/humble/setup.bash && exec ros2 topic echo "$@"',
            "pico-pose", topic, "geometry_msgs/msg/PoseStamped",
            "--no-daemon", "--field", "pose", "--flow-style", *options,
        ])
    elif choice == "4":
        project_dir = Path(__file__).resolve().parent
        open_tab(tabs, choice, "/bin/bash", "PICO 三维位姿", [
            "-c", 'source /opt/ros/humble/setup.bash && '
                  'export PYTHONPATH="$1${PYTHONPATH:+:$PYTHONPATH}" && shift && '
                  'exec /usr/bin/python3 -m ui.pose_viewer "$@"',
            "pico-viewer", str(project_dir), *options,
        ])
    elif choice == "5":
        open_tab(tabs, choice, RECORDER, "PICO 数据采集", options)
    elif choice == "7":
        script = Path(__file__).resolve().with_name("replay.py")
        title = "PICO 录制回放"
        if len(options) <= 1 and not (options and options[0].startswith("-")):
            path = select_recording(options[0] if options else None)
            if path is None:
                return
            title = f"PICO 回放 · {path.name}"
            options = [str(path)]
        open_tab(tabs, choice, "python", title, [str(script), *options])


def main(args):
    if args and args[0] in ("-h", "--help"):
        print(MENU)
        return 0
    if args and args[0] not in VALID_CHOICES:
        print(f"无效序号：{args[0]}\n{MENU}", file=sys.stderr)
        return 2

    tabs = []
    choice = args[0] if args else None
    options = args[1:]
    try:
        while True:
            if choice is None:
                print(MENU, flush=True)
                choice = input("请选择序号 [0-7]：").strip()
            if choice == "0":
                break
            if choice not in VALID_CHOICES:
                print("请输入 0 到 7 之间的序号。", file=sys.stderr)
                choice = None
                continue
            for tab in tabs.copy():
                if not tab.running():
                    os.close(tab.process_fd)
                    tabs.remove(tab)
            choices = PROGRAM_CHOICES if choice == "6" else (choice,)
            for number in choices:
                if choice == "6" and any(tab.choice == number for tab in tabs):
                    continue
                # As before, extra arguments to 6 configure the recorder.
                program_options = options if number == choice or number == "5" else []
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
