"""Check frame-to-frame pose jumps in PICO HDF5 recordings and write a JSON report."""

import argparse
import json
import sys
from pathlib import Path
from tempfile import TemporaryDirectory

import h5py
import numpy as np

from recording_files import DATA_DIR, select_recording


def check_recording(path, threshold_cm, rotation_deg, max_dt_ms):
    with h5py.File(path, "r") as file:
        stamps = file["timestamp_ns"]
        if not isinstance(stamps, h5py.Dataset) or stamps.ndim != 1 or stamps.dtype.kind not in "iu":
            raise ValueError("timestamp_ns 应为一维整数数组")
        stamps = stamps[:]
        if len(stamps) < 2:
            raise ValueError("至少需要两帧才能检查帧间变化")
        dt_ms = np.diff(stamps) / 1e6
        valid = (stamps[1:] > stamps[:-1]) & (dt_ms <= max_dt_ms)
        jumps = []
        for side in ("left", "right"):
            dataset = file[f"{side}_pose"]
            if not isinstance(dataset, h5py.Dataset) or dataset.shape != (len(stamps), 7):
                raise ValueError(f"{dataset.name} 应有 {len(stamps)} 行、7 列")
            frame = dataset.attrs.get("frame_id", "")
            if isinstance(frame, bytes):
                frame = frame.decode()
            if frame and frame != f"pico_{side}_handle_previous":
                raise ValueError(f"{dataset.name} 的坐标系 {frame} 不是上一帧的手柄坐标系")
            # Row i already contains the motion from i-1 to i.
            poses = np.asarray(dataset[1:], dtype=np.float64)
            quat = poses[:, 3:]
            if not np.isfinite(poses).all() or np.any(np.all(quat == 0, axis=1)):
                raise ValueError(f"{dataset.name} 含无效位姿或零四元数")
            distance = np.linalg.norm(poses[:, :3], axis=1) * 100
            angle = np.degrees(2 * np.arctan2(np.linalg.norm(quat[:, :3], axis=1), np.abs(quat[:, 3])))
            over_limit = distance > threshold_cm
            if rotation_deg is not None:
                over_limit |= angle > rotation_deg
            for offset in np.flatnonzero(valid & over_limit):
                index = int(offset) + 1
                jumps.append({"index": index, "frame": index + 1, "hand": side,
                              "dt_ms": float(dt_ms[offset]), "translation_cm": float(distance[offset]),
                              "rotation_deg": float(angle[offset])})
    jumps.sort(key=lambda jump: jump["index"])
    return {"frames": len(stamps), "checked_intervals": int(valid.sum()),
            "skipped_intervals": int((~valid).sum()), "jumps": jumps}


def check_data(input_dir, output, *, threshold_cm, max_dt_ms, rotation_deg, show_progress=False):
    source = input_dir.expanduser().resolve()
    if source.is_dir():
        directory = source
        paths = sorted(directory.rglob("*.h5"))
        if not paths:
            raise ValueError(f"{directory} 中没有 .h5 录制文件")
        default_report = directory / "filter_report.json"
    elif source.is_file() and source.suffix == ".h5":
        directory = source.parent
        paths = [source]
        default_report = source.with_name(f"{source.stem}_filter_report.json")
    else:
        raise ValueError(f"找不到录制目录或已保存的 .h5 文件：{source}")
    report = (output or default_report).expanduser().absolute()
    if report.suffix.lower() in {".h5", ".hdf5", ".partial"} or (report.is_file() and h5py.is_hdf5(report)):
        raise ValueError("报告路径不能指向 HDF5 录制文件")

    files = []
    for path in paths:
        result = {"file": str(path.relative_to(directory))}
        if show_progress:
            print(f"正在检查 {result['file']}…", file=sys.stderr, flush=True)
        try:
            result.update(check_recording(path, threshold_cm, rotation_deg, max_dt_ms))
        except (OSError, KeyError, TypeError, ValueError) as error:
            result["error"] = str(error)
            if show_progress:
                print(f"检查失败：{result['file']}，{error}", file=sys.stderr, flush=True)
        else:
            if show_progress:
                print(f"检查完成：共 {result['frames']} 帧，已检查 {result['checked_intervals']} 个帧间隔，"
                      f"跳过 {result['skipped_intervals']} 个。发现 {len(result['jumps'])} 条手柄跳变记录。",
                      file=sys.stderr, flush=True)
        files.append(result)
    summary = {"report": str(report), "total_files": len(files),
               "files_with_jumps": sum(bool(f.get("jumps")) for f in files),
               "failed_files": sum("error" in f for f in files)}
    payload = {"summary": summary, "input_dir": str(directory), "threshold_cm": threshold_cm,
               "rotation_deg": rotation_deg, "max_dt_ms": max_dt_ms, "files": files}
    report.parent.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(dir=report.parent) as temp:
        pending = Path(temp) / "report.json"
        with pending.open("w", encoding="utf-8") as stream:
            json.dump(payload, stream, ensure_ascii=False, indent=2, allow_nan=False)
            stream.write("\n")
        pending.replace(report)
    return summary


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("input_path", nargs="?", type=Path, help="单个 .h5 文件或录制目录，默认使用项目 data/")
    parser.add_argument("--select-recording", action="store_true", help="按录制编号检查，省略输入时列出可选编号")
    parser.add_argument("--output", type=Path, help="JSON 路径，默认在数据目录内生成 filter_report.json 或 <录制名>_filter_report.json")
    parser.add_argument("--threshold-cm", type=float, default=10.0, help="平移阈值（厘米），默认 10")
    parser.add_argument("--max-dt-ms", type=float, default=1000 / 30, help="最大帧间隔（毫秒），默认 1000/30")
    parser.add_argument("--rotation-deg", type=float, help="旋转阈值（度），默认只检查平移")
    args = parser.parse_args(argv)
    for name in ("threshold_cm", "max_dt_ms", "rotation_deg"):
        value = getattr(args, name)
        if value is not None and (not np.isfinite(value) or value <= 0):
            parser.error(f"{name} must be finite and positive")
    try:
        source = args.input_path
        if args.select_recording and (source is None or not source.expanduser().is_dir()):
            source = select_recording(source, action="检查")
            if source is None:
                return 0
        summary = check_data(source or DATA_DIR, args.output, threshold_cm=args.threshold_cm,
                             max_dt_ms=args.max_dt_ms, rotation_deg=args.rotation_deg,
                             show_progress=args.select_recording)
    except EOFError:
        return 0
    except KeyboardInterrupt:
        return 130
    except (OSError, ValueError) as error:
        parser.error(str(error))
    if args.select_recording:
        print(f"报告已保存到 {summary['report']}", file=sys.stderr, flush=True)
    if not (args.select_recording and sys.stdout.isatty()):
        print(json.dumps(summary, ensure_ascii=False))
    return 1 if summary["failed_files"] else 0


if __name__ == "__main__":
    raise SystemExit(main())
