from __future__ import annotations

import posixpath
import tarfile
from pathlib import PurePosixPath

from .i18n import tr


def validate_tar_members(members: list[tarfile.TarInfo]) -> int:
    total_size = 0
    if len(members) > 100000:
        raise RuntimeError(tr("O pacote contém arquivos demais."))
    for member in members:
        name = PurePosixPath(member.name)
        if name.is_absolute() or ".." in name.parts:
            raise RuntimeError(tr("O pacote contém um caminho inseguro."))
        if member.isreg():
            total_size += member.size
        elif not (member.isdir() or member.issym() or member.islnk()):
            raise RuntimeError(tr("O pacote contém um tipo de arquivo não permitido."))
        if member.issym():
            target = posixpath.normpath(posixpath.join(posixpath.dirname(member.name), member.linkname))
            if target == ".." or target.startswith("../") or target.startswith("/"):
                raise RuntimeError(tr("O pacote contém um link inseguro."))
        elif member.islnk():
            target = posixpath.normpath(member.linkname)
            if target == ".." or target.startswith("../") or target.startswith("/"):
                raise RuntimeError(tr("O pacote contém um link inseguro."))
        if total_size > 8 * 1024**3:
            raise RuntimeError(tr("O pacote excede o tamanho máximo permitido depois de extraído."))
    return total_size
