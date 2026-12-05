import subprocess
import hashlib
import shutil
import ffmpeg
import mmap
from pathlib import Path

arquivo = "img.dd"

hashList = []
nao_verificados = []

MarkHeader = b"DHAV"
MarkFooter = b"dhav"
offset_type = 4
offset_canal = 6
offset_tam = 12
offset_data = 16
offset_ext = 22
tam_min = 24
tam_footer = 8
tipos_video = (0xFC, 0xFD)

# ---------------------------------
def calcular_hash(arquivo):
    h = hashlib.sha256()
    with open(arquivo, "rb") as f:
        while bloco := f.read(1024*1024):
            h.update(bloco)
    return h.hexdigest()

def hash_catalog(arquivo):
    hashList.append(calcular_hash(arquivo))

def hashVerify(valor):
    return valor in hashList

# ---------------------------------

def read_u32(dados, pos):
    return int.from_bytes(dados[pos:pos + 4], "little")

def frameLimit(dados, pos, total):
    tam = read_u32(dados, pos + offset_tam)
    fim = pos + tam
    fim_sem_footer = fim - tam_footer

    if tam < tam_min or fim_sem_footer > total:
        return None

    if dados[fim_sem_footer : fim -4] == MarkFooter:
        return fim_sem_footer, fim, True

    fim_dados = min(fim, total)

    verificado = (
        fim_sem_footer == total
        or fim == total
        or dados[fim_sem_footer : fim_sem_footer + 4] == MarkHeader
        or dados[fim : fim + 4] == MarkHeader
    )

    return fim_dados, fim_sem_footer, verificado

def data_hora(valor):
    ano = 2000 + (valor >> 26)
    mes = (valor >> 22) & 0xF
    dia = (valor >> 17) & 0x1F
    hora = (valor >> 12) & 0x1F
    minuto = (valor >> 6) & 0x3F
    segundo = valor & 0x3F
    return f"{dia:02d}-{mes:02d}-{ano:04d}_{hora:02d}-{minuto:02d}-{segundo:2d}"

def FrameFilter(arquivo, saida ="cameras"):
    saida = Path(saida) / f"{Path(arquivo).name}_Extracted"
    count = {}

    with open(arquivo, "rb") as f, \
        mmap.mmap(f.fileno(), 0, access=mmap.ACCESS_READ) as dados:

        total = len(dados)
        pos = dados.find(MarkHeader)

        while pos != -1:
            limites = frameLimit(dados, pos, total)
            if limites is None:
                pos = dados.find(MarkHeader, pos + 1)
                continue

            fim_dados, proximo, verificado = limites

            canal = dados[pos + offset_canal] + 1
            quando = data_hora(read_u32(dados, pos + offset_data))

            pasta = saida / f"CAM{canal}"
            pasta.mkdir(parents=True, exist_ok=True)

            sufixo = "" if verificado else "_header"
            nome = f"{pos}_{quando}{sufixo}.dat"
            (pasta / nome).write_bytes(dados[pos:fim_dados])
            if not verificado:
                nao_verificados.append(pasta / nome)

            count[canal] = count.get(canal, 0) + 1
            pos = dados.find(MarkHeader, proximo)
    return saida, count

# ----------------------------------------------------------------------

def offset_do_nome(arquivo_dat):
    return int(arquivo_dat.name.split("_")[0])

def juntar_frames(pasta_cam):
    destino = pasta_cam.parent / f"{pasta_cam.name}.dav"
    with open(destino, "wb") as out:
        for frame in sorted(pasta_cam.glob("*.dat"), key=offset_do_nome):
            out.write(frame.read_bytes())
    return destino

def gerar_mp4(arquivo_dav):
    destino = arquivo_dav.with_suffix(".mp4")
    subprocess.run([
        "ffmpeg", "-hide_banner", "-loglevel", "error", "-y", "-f", "dhav", "-i", str(arquivo_dav),
        "-c:v", "copy", str(destino),
    ])
    return destino

# ------------------------------------------------------------------------

if __name__ == "__main__":
    hash_catalog(arquivo)

    pasta_extraida, resultado = FrameFilter(arquivo)

    if not resultado:
        raise SystemExit("Nenhum frame encontrado.")
    for canal, qtd in sorted(resultado.items()):
        print(f"CAM{canal}: {qtd} frames")
    print(f"Total: {sum(resultado.values())} frames")

    if nao_verificados:
        print(f"{len(nao_verificados)} frames sem footer e sem header pra nossa tristeza")
        for caminho in nao_verificados:
            print(f"  {caminho}")

    tem_ffmpeg = shutil.which("ffmpeg") is not None
    if not tem_ffmpeg:
        print("ffmpeg não encontrado: os .dav serão gerados, mas não os .mp4.")

    for pasta_cam in sorted(pasta_extraida.glob("CAM*/"), key=lambda p: int(p.name[3:])):
        arquivo_dav = juntar_frames(pasta_cam)
        if tem_ffmpeg:
            print(f"{pasta_cam.name}: {gerar_mp4(arquivo_dav)}")

    if hashVerify(calcular_hash(arquivo)):
        print("Integridade OK: imagens não alteradas")
    else:
        print("Atenção: HASH ALTERADO!")


# resultado = FrameFilter(arquivo)
# for canal, qtd in sorted(resultado.items()):
#     print(f"camera_{canal:02d}: {qtd} frames")



