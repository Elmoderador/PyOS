# /lib/crypto.py — criptografía del kernel (PyOS 2.0).  Uso:  include("/lib/crypto.py")
SYS_ED25519_VERIFY = 87


def ed25519_verify(pubkey, message, signature):
    """True si `signature` (64 bytes) es una firma Ed25519 válida de `message` con `pubkey`
    (32 bytes). La verificación la hace el kernel."""
    return _check(syscall(SYS_ED25519_VERIFY, pubkey, message, signature))
