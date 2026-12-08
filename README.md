# PICO 双手柄位姿采集与回放

本项目通过 XRoboToolkit 获取 PICO 左右手柄位姿。终端输出每只手柄相对上一帧的平移和旋转，三维窗口在同一个追踪坐标系中显示两只手柄。用右手柄 **A** 开始录制，按 **B** 保存到 HDF5。

## Conda 环境配置

本项目在 Ubuntu 22.04 桌面和 ROS 2 Humble 上运行。`wbc-rl` 使用 Python 3.12 管理 PICO SDK 和启动命令。发布节点和实时三维界面使用系统 Python 3.10 加载 ROS 2，采集和回放使用同一版本的 Python，并在环境内单独安装 `h5py`。本机已有完整配置时，可直接跳到本节末尾的「验证环境」。

### 1. 准备系统依赖

先安装 Conda 和 ROS 2 Humble。实时采集还需要电脑端运行 XRoboToolkit PC Service 并连接头显。安装步骤见 [ROS 2 Humble 安装指南](https://docs.ros.org/en/humble/Installation/Ubuntu-Install-Debs.html) 和 [XRoboToolkit PC Service](https://github.com/XR-Robotics/XRoboToolkit-PC-Service)。

```bash
sudo apt update
sudo apt install gnome-terminal python3-venv python3-numpy python3-scipy \
    python3-matplotlib python3-pyqt5 python3-pil
```

如需显示 PICO 4 Ultra 手柄模型，再安装 `python3-vtk9` 和 `libassimp5`，并将 `PICO_UNITY_SDK` 指向本地 PICO Unity Integration SDK 的根目录。缺少模型时，界面会用方框和坐标轴显示位姿。

### 2. 配置 wbc-rl

下面的命令在同一个 Bash 终端执行。先用 `conda env list` 查看环境。如果列表中还没有 `wbc-rl`，用下面的命令创建它。

```bash
conda create -n wbc-rl python=3.12 pip
```

激活环境，在项目根目录安装 SDK，并将项目和 SDK 链接到启动程序使用的位置。这里固定使用本机验证过的 SDK 版本。[xrobotoolkit-sdk 1.1.0](https://pypi.org/project/xrobotoolkit-sdk/1.1.0/)

```bash
source "$(conda info --base)/etc/profile.d/conda.sh"
conda activate wbc-rl
cd ~/wbc-rl/pico_api
python -m pip install 'xrobotoolkit-sdk==1.1.0'

pico_runtime="$CONDA_PREFIX/share/pico_api"
pico_sdk_dir=$(python -c 'import sysconfig; print(sysconfig.get_path("platlib") + "/xrobotoolkit_sdk")')
mkdir -p "$pico_runtime"
ln -sfnT "$PWD" "$pico_runtime/src"
ln -sfnT "$pico_sdk_dir" "$pico_runtime/xrobotoolkit_sdk"
```

使用系统 Python 创建采集和回放的虚拟环境，使它能读取系统安装的 ROS、NumPy 和 Qt 包。下面的 `pip --python` 将 `h5py` 安装到这个虚拟环境中。

```bash
if [[ ! -x "$pico_runtime/recorder-venv/bin/python" ]]; then
    /usr/bin/python3 -m venv --system-site-packages --without-pip "$pico_runtime/recorder-venv"
fi
python -m pip --python "$pico_runtime/recorder-venv/bin/python" install 'h5py==3.16.0'
```

### 3. 注册菜单使用的启动命令

在新环境中执行一次。选项 `1` 和 `5` 分别从 `$CONDA_PREFIX/bin` 调用以下两个命令，选项 `6` 也会调用它们。

```bash
cat > "$CONDA_PREFIX/bin/pico-controller-ros2" <<'BASH'
#!/usr/bin/env bash
set -e
pico_dir="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/../share/pico_api" && pwd)"
source /opt/ros/humble/setup.bash
export PYTHONPATH="$pico_dir${PYTHONPATH:+:$PYTHONPATH}"
exec /usr/bin/python3 "$pico_dir/src/pico_controller_ros2.py" "$@"
BASH

cat > "$CONDA_PREFIX/bin/pico-data-collection" <<'BASH'
#!/usr/bin/env bash
set -e
pico_dir="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/../share/pico_api" && pwd)"
source /opt/ros/humble/setup.bash
exec "$pico_dir/recorder-venv/bin/python" "$pico_dir/src/data_collection.py" "$@"
BASH

chmod +x "$CONDA_PREFIX/bin/pico-controller-ros2" "$CONDA_PREFIX/bin/pico-data-collection"
```

### 验证环境

在项目根目录运行以下命令即可检查启动入口、ROS 消息、SDK、HDF5 和 Qt。验证可以在连接手柄之前完成。

```bash
conda activate wbc-rl
source /opt/ros/humble/setup.bash
command -v pico-controller-ros2 pico-data-collection
pico_runtime="$CONDA_PREFIX/share/pico_api"
PYTHONPATH="$pico_runtime${PYTHONPATH:+:$PYTHONPATH}" /usr/bin/python3 -c \
    'import rclpy, xrobotoolkit_sdk; from geometry_msgs.msg import PoseStamped; from sensor_msgs.msg import Joy; print("ROS 和 PICO SDK 正常")'
"$pico_runtime/recorder-venv/bin/python" -c \
    'import h5py, scipy; from matplotlib.backends import backend_qt5agg; print("HDF5 和 Qt 正常", h5py.__version__)'
python replay.py --help
./start.sh --help
```

## 双机采集时设置 ROS_DOMAIN_ID

同一局域网内，ROS 2 节点默认使用域 `0`，两台电脑上的采集程序都可能收到同一组 `/pico/...` 话题。两套设备独立采集时，先让每台 PICO 头显连接到配套电脑的 XRoboToolkit PC Service，再为两台电脑选择不同的 ROS 域。[ROS 2 Humble 域 ID 说明](https://github.com/ros2/ros2_documentation/blob/humble/source/Concepts/Intermediate/About-Domain-ID.rst)

在各自的项目目录运行 `./start.sh` 或 `./start.sh 6`。终端会先显示当前 `ROS_DOMAIN_ID`。按**回车**或输入 `0` 沿用当前值，输入 `1` 可为本次采集改用新的域 ID。例如在电脑 A 输入 `31`，在电脑 B 输入 `32`。随后启动的发布、可视化和采集节点都会使用所选的域。

也可以用 `--domain-id` 指定启动时显示的初始值。

| 采集电脑 | 启动命令 |
| --- | --- |
| 电脑 A | `./start.sh --domain-id 31 6` |
| 电脑 B | `./start.sh --domain-id 32 6` |

`--domain-id` 放在菜单序号之前。省略时，初始值取自环境变量 `ROS_DOMAIN_ID`，默认是 `0`。非交互启动直接使用初始值。若要切换已运行的采集会话，先在主菜单选 `0` 保存退出，再重新启动并选择新域。

单独运行 ROS 2 命令时也要指定对应的域。例如在电脑 A 查看发布频率，可运行 `ROS_DOMAIN_ID=31 ros2 topic hz /pico/left_handle/tracking_pose`。

验证时，两台电脑都启动选项 `6`，只移动 A 的手柄，应只有 A 的三维视图跟随该动作。再移动 B 的手柄，确认只有 B 的视图跟随。

## 快速开始

1. 在已配置 `wbc-rl` Conda 环境、ROS 2 Humble 和 GNOME Terminal 的桌面上运行。将 PICO 连接到电脑端 XRoboToolkit，在设备的 **Tracking** 页面打开 **Controller** 和 **Send**。
2. 单机采集在项目目录运行以下命令，双机采集使用上一节中各自的启动命令。`start.sh` 会自动激活 `wbc-rl`，选项 `6` 一次启动发布、左右手输出、三维视图和采集程序。

   ```bash
   cd ~/wbc-rl/pico_api
   ./start.sh 6
   ```

3. 移动手柄，确认三维窗口中的左右手柄随之移动。按右手柄 **A** 开始一段录制，按 **B** 停止并保存。采集标签页会显示文件路径、已保存帧数和跳过帧数。再次按 **A** 可以录下一段。
4. 在原终端的主菜单输入 `7`，选择刚保存的编号回放。完成后在主菜单输入 `0`，保存进行中的录制并关闭本次启动的程序和标签页。

## 启动菜单

运行 `./start.sh` 进入菜单，也可以用 `./start.sh 序号` 直接选择。菜单保留在原终端，启动的程序共用另一个 GNOME Terminal 窗口，各占一个标签页。

| 序号 | 功能 |
| --- | --- |
| 1 | 发布双手柄的追踪位姿、帧间增量和按键 |
| 2 | 实时输出左手柄的帧间增量 |
| 3 | 实时输出右手柄的帧间增量 |
| 4 | 在同一个三维视图中显示左右手柄及各自的坐标轴 |
| 5 | 启动 HDF5 采集，等待右手柄 A/B 按键 |
| 6 | 一键启动 1–5 |
| 7 | 列出 `data/` 中已保存的录制，选择文件回放 |
| 0 | 保存并退出本次菜单会话 |

单独使用选项 2–5 时，先用选项 1 启动发布节点。回放直接读取文件，可以离线使用。

## 录制文件与回放

录制默认保存在项目的 `data/` 目录。从空目录开始，文件依次命名为 `1.h5`、`2.h5`、`3.h5`。重启后从已有最大编号继续，正在写入的 `.h5.partial` 文件也会占用编号。保存完成后，文件才会出现在回放列表中。

```bash
./start.sh replay             # 列出录制，选择要播放的文件
./start.sh replay 1           # 直接回放 data/1.h5
./start.sh replay data/1.h5   # 按路径回放
```

在文件列表中输入编号或文件名，直接回车播放最近修改的录制，输入 `0` 返回主菜单。回放按记录的时间戳播放，窗口顶部显示文件名。按**空格**暂停或继续，拖动下方的**帧滑块**可定位到某一帧，播完后按空格重播。

## 位姿、ROS 话题与 HDF5 格式

下表中的 `<side>` 取 `left` 或 `right`。每条位姿包含 `x, y, z, qx, qy, qz, qw`，位置单位是米，四元数的实部 `qw` 位于最后一列。

| ROS 2 话题 | 消息类型 | 表示的量 |
| --- | --- | --- |
| `/pico/<side>_handle/pose` | `geometry_msgs/msg/PoseStamped` | 该手柄相对上一帧的运动，在上一帧的手柄局部坐标系中表达 |
| `/pico/<side>_handle/tracking_pose` | `geometry_msgs/msg/PoseStamped` | 该手柄在共同坐标系 `pico_tracking` 下的位置和朝向，用于同时显示双手 |
| `/pico/<side>_handle/joy` | `sensor_msgs/msg/Joy` | 按键、摇杆、扳机和握把输入。右手的 `buttons[0]` 和 `buttons[1]` 对应 A 和 B |

设 `T[k]` 为手柄第 k 帧的追踪位姿，帧间增量为 `inverse(T[k-1]) @ T[k]`。手柄静止时，平移增量接近零，旋转增量接近单位四元数 `[0, 0, 0, 1]`。刚开始追踪或追踪恢复时，第一帧用于建立参考，从第二个连续有效帧开始输出增量。

新录制的 HDF5 文件按 ROS 消息时间戳对齐左右手，以下数据集共用帧索引，`N` 为保存的帧数。

| 数据集 | 形状与类型 | 内容 |
| --- | --- | --- |
| `timestamp_ns` | `(N,)`，int64 | 来自 ROS `header.stamp` 的时间戳，单位为纳秒 |
| `left_pose`、`right_pose` | 各 `(N, 7)`，float64 | 左右手柄各自的帧间增量 |
| `left_tracking_pose`、`right_tracking_pose` | 各 `(N, 7)`，float64 | 双手在共同追踪坐标系中的位姿，可还原双手间距和朝向 |

某一帧缺少任一手柄的有效增量时，采集程序会跳过该帧，累计数保存在文件属性 `skipped_frames` 中。若双手增量有效，但某只手的追踪位姿缺失，该手对应的追踪数据行填为 `NaN`。对于只保存帧间增量的旧录制，回放会逐帧还原各手运动，画面中的初始位置和朝向为示意。

## 代码位置

| 路径 | 职责 |
| --- | --- |
| `start.sh`、`terminal_menu.py` | 激活环境、显示菜单、管理终端标签页 |
| `xr_client.py`、`pico_controller_ros2.py`、`pico_pose.py` | 读取 SDK 数据、发布 ROS 话题、计算帧间位姿 |
| `data_collection.py`、`recording_files.py` | 按键采集、写入 HDF5、分配编号和选择文件 |
| `replay.py`、`recording_data.py` | 回放入口、读取新旧格式的录制 |
| `ui/` | 实时与回放的三维界面、手柄模型及坐标轴绘制 |
