#!/usr/bin/env bash
set -e

valid_domain_id() {
    [[ $1 =~ ^[0-9]{1,3}$ ]] && (( 10#$1 <= 232 ))
}

pico_domain_id=
if [[ ${1:-} == --domain-id ]]; then
    if ! valid_domain_id "${2:-}"; then
        echo "--domain-id 需要一个 0 到 232 的整数，例如 ./start.sh --domain-id 31 7" >&2
        exit 2
    fi
    pico_domain_id=$((10#$2))
    shift 2
fi

if [[ ${1:-} == replay ]]; then
    shift
    set -- 8 "$@"
fi

activate_wbc_rl() {
    [[ ${CONDA_DEFAULT_ENV:-} != wbc-rl ]] || return 0
    local conda_cmd conda_base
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
}

case ${1:-} in
    filter|9)
        filter_mode=$1
        shift
        if [[ $filter_mode == 9 ]]; then
            set -- --select-recording "$@"
        fi
        filter_python=python3
        if ! python3 -c 'import h5py, numpy' 2>/dev/null; then
            activate_wbc_rl
            recorder_python="$CONDA_PREFIX/share/pico_api/recorder-venv/bin/python"
            if [[ -x $recorder_python ]]; then
                filter_python="$recorder_python"
            fi
        fi
        exec "$filter_python" "$(dirname -- "${BASH_SOURCE[0]}")/filter_data.py" "$@"
        ;;
    0|-h|--help) ;;
    *) activate_wbc_rl ;;
esac

if [[ ${1:-} == -h || ${1:-} == --help ]]; then
    echo "用法：./start.sh [--domain-id ID] [序号、replay 或 filter] [参数...]"
fi
if [[ -n $pico_domain_id ]]; then
    set -- --domain-id "$pico_domain_id" "$@"
fi

exec /usr/bin/python3 "$(dirname -- "${BASH_SOURCE[0]}")/terminal_menu.py" "$@"
