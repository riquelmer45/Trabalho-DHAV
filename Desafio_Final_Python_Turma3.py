# Desafio final de python.
# Dupla: Anderson Riquelmer e William Silva

import subprocess
import hashlib
import shutil
import mmap
from pathlib import Path

arquivo = "img.dd"

hashList = []
nao_verificados = []

MarkHeader = b"DHAV"
MarkFooter = b"dhav"

offset_canal = 6
offset_tam = 12
offset_data = 16

tam_min = 24
tam_footer = 8


def calcular_hash(caminho):
    h = hashlib.sha256()
    with open(caminho, "rb") as f:
        while bloco := f.read(1024 * 1024):
            h.update(bloco)
    return h.hexdigest()


def hash_catalog(caminho):
    hashList.append(calcular_hash(caminho))


def hashVerify(valor):
    return valor in hashList


def read_u32(dados, pos):
    return int.from_bytes(dados[pos:pos + 4], "little")


def frameLimit(dados, pos, total):
    if pos + offset_tam + 4 > total:
        return None

    tam = read_u32(dados, pos + offset_tam)
    if tam < tam_min:
        return None

    fim = pos + tam
    fim_sem_footer = fim - tam_footer

    if fim_sem_footer > total:
        return None

    if fim <= total and dados[fim_sem_footer:fim_sem_footer + 4] == MarkFooter:
        return fim_sem_footer, fim, True

    if (
        fim_sem_footer + len(MarkHeader) <= total
        and dados[fim_sem_footer:fim_sem_footer + 4] == MarkHeader
    ):
        return fim, fim_sem_footer, True

    if fim + len(MarkHeader) <= total and dados[fim:fim + 4] == MarkHeader:
        return fim, fim, True

    if fim_sem_footer == total or fim == total:
        return min(fim, total), total, True

    fim_dados = min(fim, total)
    proximo = min(fim_sem_footer, total)
    return fim_dados, proximo, False


def data_hora(valor):
    ano = 2000 + (valor >> 26)
    mes = (valor >> 22) & 0xF
    dia = (valor >> 17) & 0x1F
    hora = (valor >> 12) & 0x1F
    minuto = (valor >> 6) & 0x3F
    segundo = valor & 0x3F
    return (
        f"{dia:02d}-{mes:02d}-{ano:04d}_"
        f"{hora:02d}-{minuto:02d}-{segundo:02d}"
    )


def FrameFilter(caminho_arquivo, saida="cameras"):
    pasta_saida = Path(saida) / f"{Path(caminho_arquivo).name}_Extracted"
    count = {}

    if pasta_saida.exists():
        for antigo in pasta_saida.glob("CAM*/*.dat"):
            antigo.unlink()

    nao_verificados.clear()

    with open(caminho_arquivo, "rb") as f, mmap.mmap(
        f.fileno(), 0, access=mmap.ACCESS_READ
    ) as dados:
        total = len(dados)
        pos = dados.find(MarkHeader)

        while pos != -1:
            limites = frameLimit(dados, pos, total)

            if limites is None:
                pos = dados.find(MarkHeader, pos + 1)
                continue

            fim_dados, proximo, verificado = limites

            if fim_dados <= pos:
                pos = dados.find(MarkHeader, pos + 1)
                continue

            canal = dados[pos + offset_canal] + 1
            quando = data_hora(read_u32(dados, pos + offset_data))

            pasta = pasta_saida / f"CAM{canal}"
            pasta.mkdir(parents=True, exist_ok=True)

            sufixo = "" if verificado else "_nao_verificado"
            nome = f"{pos}_{quando}{sufixo}.dat"
            caminho_frame = pasta / nome

            caminho_frame.write_bytes(dados[pos:fim_dados])

            if not verificado:
                nao_verificados.append(caminho_frame)

            count[canal] = count.get(canal, 0) + 1

            if proximo <= pos:
                proximo = pos + 1

            pos = dados.find(MarkHeader, proximo)

    return pasta_saida, count


def offset_do_nome(arquivo_dat):
    return int(arquivo_dat.name.split("_")[0])


def juntar_frames(pasta_cam):
    destino = pasta_cam.parent / f"{pasta_cam.name}.dav"

    with open(destino, "wb") as out:
        frames = sorted(pasta_cam.glob("*.dat"), key=offset_do_nome)
        for frame in frames:
            with open(frame, "rb") as entrada:
                shutil.copyfileobj(entrada, out)

    return destino


def gerar_mp4(arquivo_dav):
    destino = arquivo_dav.with_suffix(".mp4")

    resultado = subprocess.run(
        [
            "ffmpeg",
            "-hide_banner",
            "-loglevel",
            "error",
            "-y",
            "-f",
            "dhav",
            "-i",
            str(arquivo_dav),
            "-c:v",
            "copy",
            str(destino),
        ],
        capture_output=True,
        text=True,
    )

    if resultado.returncode != 0:
        print(f"Erro ao converter {arquivo_dav.name}:")
        print(resultado.stderr.strip())
        return None

    return destino


if __name__ == "__main__":
    hash_catalog(arquivo)

    pasta_extraida, resultado = FrameFilter(arquivo)

    if not resultado:
        raise SystemExit("Nenhum frame encontrado.")

    for canal, qtd in sorted(resultado.items()):
        print(f"CAM{canal}: {qtd} frames")

    print(f"Total: {sum(resultado.values())} frames")

    if nao_verificados:
        print(
            f"{len(nao_verificados)} frames sem limite verificado:"
        )
        for caminho in nao_verificados:
            print(f"  {caminho}")

    tem_ffmpeg = shutil.which("ffmpeg") is not None

    if not tem_ffmpeg:
        print("sem ffmpeg: gerar .dav, mas nao os .mp4.")

    for pasta_cam in sorted(
        pasta_extraida.glob("CAM*/"),
        key=lambda p: int(p.name[3:]),
    ):
        arquivo_dav = juntar_frames(pasta_cam)

        if tem_ffmpeg:
            arquivo_mp4 = gerar_mp4(arquivo_dav)
            if arquivo_mp4:
                print(f"{pasta_cam.name}: {arquivo_mp4}")

    if hashVerify(calcular_hash(arquivo)):
        print("Integridade OK: arquivo original não foi alterado.")
    else:
        print("Atenção: HASH ALTERADO!")
