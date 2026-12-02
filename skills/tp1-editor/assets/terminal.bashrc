# Used only by the TP-1 host's remote-editor terminal profile.
export NAIS_TP1_SLURM_READY=0
if [[ -r "$HOME/.bashrc" ]]; then
    source "$HOME/.bashrc"
fi

if ! type module >/dev/null 2>&1 && [[ -n "${NAIS_TP1_MODULE_INIT:-}" ]]; then
    if ! source "$NAIS_TP1_MODULE_INIT"; then
        printf '%s\n' '[NAIS] Module initialization failed; this terminal is not ready for Slurm.' >&2
        return 1
    fi
fi

if ! type module >/dev/null 2>&1; then
    printf '%s\n' '[NAIS] module is unavailable; configure the verified site initialization path for this profile.' >&2
    return 1
fi
if ! module load slurm; then
    printf '%s\n' '[NAIS] module load slurm failed; this terminal is not ready for Slurm.' >&2
    return 1
fi
if ! command -v sinfo >/dev/null || ! command -v squeue >/dev/null; then
    printf '%s\n' '[NAIS] Slurm commands are unavailable after module loading; this terminal is not ready.' >&2
    return 1
fi
export NAIS_TP1_SLURM_READY=1
