#!/usr/bin/env python3
"""Choose a saved HDF5 recording or replay the file given on the command line."""

import argparse
import os
import sys
from pathlib import Path


def main():
    from recording_data import load_recording
    from recording_files import select_recording

    parser = argparse.ArgumentParser(description="在同一三维视图中回放左右手柄位姿")
    parser.add_argument("file", nargs="?", help="录制编号、文件名或路径。省略时列出 data/ 中的录制")
    args = parser.parse_args()
    try:
        path = select_recording(args.file)
        if path is None:
            return
        seconds, poses, caption = load_recording(path)
    except (EOFError, KeyboardInterrupt):
        return
    except (OSError, ValueError) as error:
        parser.exit(1, f"无法回放：{error}\n")

    import matplotlib
    matplotlib.use("Qt5Agg")
    from ui.replay_viewer import ReplayViewer, plt

    print(f"正在回放 {path}", flush=True)
    viewer = ReplayViewer(path.name, seconds, poses, caption)
    try:
        plt.show()
    finally:
        viewer.timer.stop()


if __name__ == "__main__":
    # wbc-rl keeps the compatible HDF5 and desktop GUI stack in its recorder venv.
    runtime = Path(sys.prefix) / "share/pico_api/recorder-venv/bin/python"
    if runtime.is_file():
        os.execv(runtime, [str(runtime), str(Path(__file__).resolve()), *sys.argv[1:]])
    main()
