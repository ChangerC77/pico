# PICO 双手柄位姿采集与回放

本项目通过 XRoboToolkit 获取 PICO 左右手柄位姿。每只手柄通过 ROS 2 的 `absolute_pose` 话题发布 SDK 追踪坐标系中的原始绝对位姿，通过 `relative_pose` 话题发布相对上一帧的平移和旋转。终端显示相对位姿，三维窗口用绝对位姿显示双手。按右手柄 **A** 开始录制两类位姿，按 **B** 保存到 HDF5。

## Conda 环境配置

本项目在 Ubuntu 22.04 桌面和 ROS 2 Humble 上运行。`wbc-rl` 使用 Python 3.12 管理 PICO SDK 和启动命令。发布节点和实时三维界面使用系统 Python 3.10 加载 ROS 2，采集和回放使用同一版本的 Python，并在环境内单独安装 `h5py`。本机已有完整配置时，可直接跳到本节末尾的「验证环境」。

### 1. 准备系统依赖

先安装 Conda 和 ROS 2 Humble。实时采集还需要电脑端运行 XRoboToolkit PC Service 并连接头显。安装步骤见 [ROS 2 Humble 安装指南](https://docs.ros.org/en/humble/Installation/Ubuntu-Install-Debs.html) 和 [XRoboToolkit PC Service](https://github.com/XR-Robotics/XRoboToolkit-PC-Service)。

```bash
sudo apt update
sudo apt install gnome-terminal python3-venv python3-numpy python3-scipy \
    python3-matplotlib python3-pyqt5 python3-pil
```

实时可视化和回放从项目的 [assets/pico4u/](assets/pico4u/) 读取左右手柄的 FBX 模型和共用的 PNG 贴图。资源来自 PICO Unity Integration SDK 3.1.2，随附 [PICO 版权声明](assets/pico4u/LICENSE.md)。显示模型还需安装 `python3-vtk9` 和 `libassimp5`。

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

在新环境中执行一次。`2 发布位姿` 和 `6 保存数据` 分别从 `$CONDA_PREFIX/bin` 调用以下两个命令，`7 数据采集` 会同时启动它们。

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

### 项目目录外的运行文件

| 文件或目录 | 用途 |
| --- | --- |
| `$CONDA_PREFIX/bin/pico-controller-ros2`、`$CONDA_PREFIX/bin/pico-data-collection` | 菜单调用的启动脚本，按上一节生成。 |
| `$CONDA_PREFIX/share/pico_api/` | `src` 链接到本项目，`xrobotoolkit_sdk` 链接到已安装的 Python SDK，`recorder-venv/` 提供采集和回放环境。移动项目后需更新 `src` 链接。 |
| `/opt/ros/humble/`、`/opt/apps/roboticsservice/` | 本机安装的 ROS 2 Humble 和 XRoboToolkit PC Service，用于实时发布与采集。 |
| `${XDG_CONFIG_HOME:-$HOME/.config}/pico_api/<主机名>/ros_domain_id` | 菜单为当前用户和电脑保存的 ROS 域 ID。 |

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

在各自的项目目录运行 `./start.sh`。主菜单会显示当前 `ROS_DOMAIN_ID`。选 `1 修改ROS_DOMAIN_ID`，分别输入各自的域 ID，例如电脑 A 用 `31`，电脑 B 用 `32`。保存后回到主菜单，选 `7 数据采集`。下次直接运行 `./start.sh 7` 即可使用已保存的域。

也可以用 `--domain-id` 指定域 ID。启动采集时，脚本会把最终选定的值保存为本机下次启动的默认值。

| 采集电脑 | 启动命令 |
| --- | --- |
| 电脑 A | `./start.sh --domain-id 31 7` |
| 电脑 B | `./start.sh --domain-id 32 7` |

`--domain-id` 放在菜单序号之前，优先于本机保存的值。首次启动且未指定参数时，脚本读取环境变量 `ROS_DOMAIN_ID`，默认是 `0`。设置按用户和主机名保存在 `${XDG_CONFIG_HOME:-$HOME/.config}/pico_api/<主机名>/ros_domain_id`。若要切换已运行的采集会话，在主菜单选 `1` 保存新域，再选 `0` 保存退出。重新启动后，所有节点一起切换到新域。

单独运行 ROS 2 命令时也要指定对应的域。例如在电脑 A 查看发布频率，可运行 `ROS_DOMAIN_ID=31 ros2 topic hz /pico/left_handle/absolute_pose`。

验证时，两台电脑都启动选项 `7`，只移动 A 的手柄，应只有 A 的三维视图跟随该动作。再移动 B 的手柄，确认只有 B 的视图跟随。

## 快速开始

1. 在已配置 `wbc-rl` Conda 环境、ROS 2 Humble 和 GNOME Terminal 的桌面上运行。将 PICO 连接到电脑端 XRoboToolkit，在设备的 **Tracking** 页面打开 **Controller** 和 **Send**。
2. 单机采集在项目目录运行以下命令，双机采集使用上一节中各自的启动命令。`start.sh` 会自动激活 `wbc-rl`。`7 数据采集` 一次启动选项 2–6，包括发布位姿、输出左右手位姿、可视化和保存数据。

   ```bash
   cd ~/wbc-rl/pico_api
   ./start.sh 7
   ```

3. 移动手柄，确认「PICO 可视化」窗口中的左右手柄随之移动。按右手柄 **A** 开始录制，按 **B** 停止并保存。「PICO 保存数据」标签页会显示文件路径、已保存帧数和跳过帧数。再次按 **A** 可以录下一段。
4. 在原终端选 `8 回放位姿`，输入刚保存的录制编号。结束时选 `0 退出程序`，进行中的录制会保存，本次启动的程序和标签页会关闭。

## 启动菜单

运行 `./start.sh` 进入菜单，也可以用 `./start.sh 序号` 直接选择。修改域 ID 和检查数据都在当前终端完成。选项 2–6 和回放位姿在另一个 GNOME Terminal 窗口中打开各自的标签页。

| 序号 | 功能 |
| --- | --- |
| 1 | 修改ROS_DOMAIN_ID |
| 2 | 发布位姿 |
| 3 | 输出左手位姿 |
| 4 | 输出右手位姿 |
| 5 | 可视化 |
| 6 | 保存数据 |
| 7 | 数据采集 |
| 8 | 回放位姿 |
| 9 | 检查数据 |
| 0 | 退出程序 |

单独使用选项 3–6 时，先启动 `2 发布位姿`。左右手输出显示各自的帧间相对位姿，可视化窗口显示两只手柄的绝对位姿。`8 回放位姿` 和 `9 检查数据` 都可离线使用。

## 录制文件与回放

录制默认保存在项目的 `data/` 目录。从空目录开始，文件依次命名为 `1.h5`、`2.h5`、`3.h5`。重启后从已有最大编号继续，正在写入的 `.h5.partial` 文件也会占用编号。保存完成后，文件才会出现在回放列表中。

```bash
./start.sh replay             # 列出录制，选择要播放的文件
./start.sh replay 1           # 直接回放 data/1.h5
./start.sh replay data/1.h5   # 按路径回放
```

在文件列表中输入编号或文件名，直接回车播放最近修改的录制，输入 `0` 返回主菜单。回放按记录的时间戳播放，窗口顶部显示文件名。按**空格**暂停或继续，拖动下方的**帧滑块**可定位到某一帧，播完后按空格重播。

### 检查录制数据

在菜单选 `9 检查数据`，或直接运行 `./start.sh 9`，终端会列出 `data/` 中已保存的录制。输入数据集序号并按回车，例如输入 `301` 只检查 `data/301.h5`。终端会显示正在检查的文件、跳变记录数和报告路径（如 `data/301_filter_report.json`）。从交互菜单启动时，查看结果后按回车返回主菜单。在文件列表输入 `0` 可以取消，也可以用 `./start.sh 9 301` 直接指定序号。

批量检查整个目录时，运行 `./start.sh filter`。它会递归检查 `data/` 下的 `.h5` 文件，默认报告为 `data/filter_report.json`。单文件和批量检查都支持自定阈值和报告路径。

```bash
./start.sh filter
./start.sh filter data --output data/report.json --threshold-cm 5 --rotation-deg 15 --max-dt-ms 33.333
```

检查器读取 `left_pose` 和 `right_pose` 的帧间增量。默认在相邻时间戳间隔大于零且不超过 `1000/30` 毫秒时，标记平移超过 10 厘米的手柄。指定 `--rotation-deg` 后，旋转超过阈值也会被标记。参数只填数值，单位分别为厘米、度和毫秒。

JSON 报告按文件列出跳变所在的手柄、帧号（从 1 开始）、数组索引（从 0 开始）、帧间隔、平移距离和旋转角。终端摘要中的 `files_with_jumps` 是发现跳变的文件数，`failed_files` 是未能读取或检查的文件数。

## 位姿、ROS 话题与 HDF5 格式

发布节点以 **60 Hz** 轮询 SDK，仅在收到新的有效追踪帧时发布位姿。位姿消息类型为 `geometry_msgs/msg/PoseStamped`，位置单位是米，四元数顺序为 `[qx, qy, qz, qw]`。

| 左手柄话题 | 右手柄话题 | 含义 |
| --- | --- | --- |
| `/pico/left_handle/absolute_pose` | `/pico/right_handle/absolute_pose` | SDK 在共同坐标系 `pico_tracking` 中返回的原始位置和四元数 |
| `/pico/left_handle/relative_pose` | `/pico/right_handle/relative_pose` | 手柄相对上一帧的平移和旋转，在上一帧的手柄局部坐标系中表达 |
| `/pico/left_handle/joy` | `/pico/right_handle/joy` | `sensor_msgs/msg/Joy`，包含按键、摇杆、扳机和握把输入。右手的 `buttons[0]` 和 `buttons[1]` 对应 A 和 B |

每只手柄的首个有效帧先发布绝对位姿并建立参考。从第二个连续有效帧起，节点同时发布绝对位姿和相对位姿，两条消息的 `header.stamp` 相同。追踪中断后重新建立参考。设 `T[k]` 为手柄第 k 帧的绝对位姿，帧间增量为 `inverse(T[k-1]) @ T[k]`。手柄静止时，平移增量接近零，旋转增量接近单位四元数 `[0, 0, 0, 1]`。

新录制的 HDF5 文件按 ROS 消息时间戳对齐左右手。以下数据集共用帧索引，`N` 为保存的帧数。每行位姿的列顺序为 `[x, y, z, qx, qy, qz, qw]`。

| 数据集 | 形状与类型 | 内容 |
| --- | --- | --- |
| `timestamp_ns` | `(N,)`，int64 | 来自 ROS `header.stamp` 的时间戳，单位为纳秒 |
| `left_pose`、`right_pose` | 各 `(N, 7)`，float64 | 来自各手柄的 `relative_pose` 话题，记录帧间增量 |
| `left_tracking_pose`、`right_tracking_pose` | 各 `(N, 7)`，float64 | 来自各手柄的 `absolute_pose` 话题，记录共同追踪坐标系中的绝对位姿 |

某一帧缺少任一手柄的有效增量时，采集程序会跳过该帧，累计数保存在文件属性 `skipped_frames` 中。若双手增量有效，但某只手的追踪位姿缺失，该手对应的追踪数据行填为 `NaN`。对于只保存帧间增量的旧录制，回放会逐帧还原各手运动，画面中的初始位置和朝向为示意。

## 代码位置

| 路径 | 职责 |
| --- | --- |
| `start.sh`、`terminal_menu.py` | 激活环境、显示菜单、管理终端标签页 |
| `xr_client.py`、`pico_controller_ros2.py`、`pico_pose.py` | 读取 SDK 数据、发布 ROS 话题、计算帧间位姿 |
| `data_collection.py`、`recording_files.py` | 按键采集、写入 HDF5、分配编号和选择文件 |
| `replay.py`、`recording_data.py` | 回放入口、读取新旧格式的录制 |
| `filter_data.py` | 检查数据，生成位姿跳变的 JSON 报告 |
| `ui/` | 实时与回放的三维界面、手柄模型及坐标轴绘制 |
| `assets/pico4u/` | PICO 4 Ultra 左右手柄原始模型、贴图和版权声明 |
