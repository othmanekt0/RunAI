"""Verify the local RAG pipeline and warm up the configured models."""
import sys
from time import monotonic

from runai.assistant_channels import check_assistant


def main():
    start = monotonic()
    try:
        check_assistant()
    except (OSError, RuntimeError, ValueError, KeyError, TypeError) as error:
        print(f"Assistant indisponible : {error}", file=sys.stderr)
        return 1
    print(f"Assistant prêt ({monotonic() - start:.1f} s). Citation NHS, page 1, vérifiée.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
