"""Absolute-path entry point for MCP clients, independent of their working directory."""
if __name__ == '__main__':
    from pathlib import Path
    import sys
    sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
    from nais.cli import main
    main()
