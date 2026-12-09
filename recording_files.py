"""Allocate numbered recording files and select completed recordings."""

import os
import re
from itertools import count
from pathlib import Path

DATA_DIR = Path(__file__).resolve().parent / "data"


def reserve_recording(directory):
    directory.mkdir(parents=True, exist_ok=True)
    numbers = []
    for path in directory.iterdir():
        match = re.fullmatch(r"([0-9]+)\.h5(?:\.partial)?", path.name)
        if match:
            numbers.append(int(match[1]))
    for number in count(max(numbers, default=0) + 1):
        path = directory / f"{number}.h5"
        partial = path.with_suffix(".h5.partial")
        try:
            partial.touch(exist_ok=False)
        except FileExistsError:
            continue
        # Another recorder may have finished this number since the directory scan.
        if not os.path.lexists(path):
            return path, partial
        partial.unlink()


def select_recording(argument=None, directory=DATA_DIR, *, action="回放"):
    if argument is not None:
        path = Path(argument).expanduser()
        if path.parent == Path(".") and not path.is_file():
            name = path.name
            path = directory / name
            if re.fullmatch(r"[0-9]+", name):
                number = int(name)
                # Earlier versions used four-digit filenames.
                names = (f"{name}.h5", f"{number}.h5", f"{number:04d}.h5")
                path = next((directory / n for n in names if (directory / n).is_file()),
                            directory / f"{number}.h5")
        if not path.is_file():
            raise FileNotFoundError(f"找不到录制文件 {path}")
        return path.resolve()

    files = sorted((p for p in directory.glob("*.h5") if p.is_file()),
                   key=lambda p: (p.stat().st_mtime_ns, p.name), reverse=True)
    if not files:
        raise FileNotFoundError(f"{directory} 中没有已保存的 .h5 文件，请先录制并按 B 保存。")
    print(f"请选择要{action}的录制文件（{directory}）")
    # Keep a numeric recording's menu number stable, even when files are removed.
    numbered = {}
    for path in sorted(files, key=lambda p: len(p.stem)):
        if re.fullmatch(r"[0-9]+", path.stem) and int(path.stem) > 0:
            numbered.setdefault(int(path.stem), path)
    numbered_files = set(numbered.values())
    other_files = (path for path in files if path not in numbered_files)
    numbered.update(enumerate(other_files, start=max(numbered, default=0) + 1))
    choices = {}
    for i, path in sorted(numbered.items()):
        print(f"  {i}  {path.name}")
        choices[str(i)] = choices[path.name] = path
    prompt = "输入列表序号或文件名（回车播放最新，0 返回）：" if action == "回放" else "请输入数据集序号（0 返回）："
    while True:
        answer = input(prompt).strip()
        if answer == "0":
            return None
        if not answer and action == "回放":
            return files[0]
        selected = choices.get(answer) or choices.get(f"{answer}.h5")
        if selected is not None:
            return selected
        print("未找到该录制，请从列表中选择。")
