#!/usr/bin/env bash
set -e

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

exec /usr/bin/python3 "$(dirname -- "${BASH_SOURCE[0]}")/terminal_menu.py" "$@"
