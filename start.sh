#!/usr/bin/env bash
set -e

valid_domain_id() {
    [[ $1 =~ ^[0-9]{1,3}$ ]] && (( 10#$1 <= 232 ))
}

prompt_domain_id() {
    local choice new_id
    while true; do
        read -r -p "回车或 0 沿用当前域，1 修改域 ID：" choice || exit 0
        case $choice in
            ''|0) return 0 ;;
            1) break ;;
            *) echo "请输入 0 或 1。" ;;
        esac
    done

    while true; do
        read -r -p "请输入新的域 ID（0–232，回车沿用当前值）：" new_id || exit 0
        [[ -n $new_id ]] || return 0
        if valid_domain_id "$new_id"; then
            export ROS_DOMAIN_ID=$((10#$new_id))
            echo "本次采集使用 ROS_DOMAIN_ID=$ROS_DOMAIN_ID"
            return 0
        fi
        echo "域 ID 必须是 0 到 232 的整数。"
    done
}

pico_domain_id=
if [[ ${1:-} == --domain-id ]]; then
    if ! valid_domain_id "${2:-}"; then
        echo "--domain-id 需要一个 0 到 232 的整数，例如 ./start.sh --domain-id 31 6" >&2
        exit 2
    fi
    pico_domain_id=$((10#$2))
    shift 2
fi

if [[ ${1:-} == replay ]]; then
    shift
    set -- 7 "$@"
fi

if [[ ${CONDA_DEFAULT_ENV:-} != wbc-rl && ! ${1:-} =~ ^(0|-h|--help)$ ]]; then
    conda_cmd=${CONDA_EXE:-conda}
    if command -v "$conda_cmd" >/dev/null; then
        conda_base=$("$conda_cmd" info --base)
    else
        conda_base="$HOME/system/miniconda3"
    fi
    if [[ ! -r "$conda_base/etc/profile.d/conda.sh" ]]; then
        echo "找不到 Conda，请在能运行 conda activate wbc-rl 的终端启动。" >&2
        exit 1
    fi
    source "$conda_base/etc/profile.d/conda.sh"
    conda activate wbc-rl
fi

if [[ -n $pico_domain_id ]]; then
    export ROS_DOMAIN_ID="$pico_domain_id"
fi
case ${1:-} in
    -h|--help) echo "用法：./start.sh [--domain-id ID] [序号或 replay] [参数...]" ;;
    ''|[1-6])
        echo "当前 ROS_DOMAIN_ID=${ROS_DOMAIN_ID:-0}"
        if [[ -t 0 ]]; then
            prompt_domain_id
        fi
        ;;
esac

exec /usr/bin/python3 "$(dirname -- "${BASH_SOURCE[0]}")/terminal_menu.py" "$@"
