from nais.cli import main

if __name__ == '__main__':
    import sys
    if sys.argv[1:] == ['--verify-runtime']:
        # --help alone misses lazy imports needed for HTTPS and Windows menus.
        import bz2
        import ctypes
        import hashlib
        import json
        import lzma
        import ssl
        import xml.parsers.expat
        import questionary
        from prompt_toolkit.input import create_pipe_input
        from prompt_toolkit.output import DummyOutput
        assert bz2.decompress(bz2.compress(b'nais')) == b'nais'
        assert lzma.decompress(lzma.compress(b'nais')) == b'nais'
        assert hashlib.sha256(b'nais').hexdigest()
        assert xml.parsers.expat.ParserCreate()
        assert ctypes.sizeof(ctypes.c_void_p) > 0
        ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
        assert callable(questionary.select) and callable(questionary.checkbox)
        with create_pipe_input() as keyboard:
            keyboard.send_text('\x1b[B\r')
            result = questionary.select('Runtime selection check', choices=['Codex', 'Claude'],
                                        input=keyboard, output=DummyOutput()).unsafe_ask()
            assert result == 'Claude'
        with create_pipe_input() as keyboard:
            keyboard.send_text('\x1b[B \r')
            result = questionary.checkbox('Runtime checkbox check',
                choices=[questionary.Choice('Codex', checked=True), 'Claude'],
                input=keyboard, output=DummyOutput()).unsafe_ask()
            assert result == ['Codex', 'Claude']
        print(json.dumps({'runtime': 'OK', 'tls': ssl.OPENSSL_VERSION,
                          'menus': 'keyboard-smoke-passed', 'platform': sys.platform}))
    else:
        main()
