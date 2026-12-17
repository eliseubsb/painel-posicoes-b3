import io
import re
import zipfile
import streamlit as st
import pandas as pd
import numpy as np
from pypdf import PdfReader
import plotly.graph_objects as go

st.set_page_config(
    page_title="Leitor de Posições B3 — WIN / IBOV (Até 50 Arquivos)",
    page_icon="📊",
    layout="wide",
    initial_sidebar_state="collapsed",
)

st.markdown(
    """
<style>
    .stApp { background-color: #090C10; color: #E2E8F0; }
    label[data-testid="stWidgetLabel"] p { color: #E2E8F0 !important; font-weight: 600 !important; }
    .legenda-box {
        background-color: #11161D;
        border: 1px solid #232A34;
        border-radius: 8px;
        padding: 12px 14px;
        margin-top: 6px;
        margin-bottom: 18px;
        font-size: 0.85rem;
        line-height: 1.5;
        color: #E2E8F0;
    }
</style>
""",
    unsafe_allow_html=True,
)

ATIVOS_BOLSA = {
    "VALE": 58.50,
    "PETR": 37.80,
    "ITUB": 38.50,
    "B3SA": 12.80,
    "BBDC": 15.20,
    "BPAC": 36.00,
    "BBAS": 28.40,
    "BBSE": 34.10,
    "ELET": 41.20,
    "WEGE": 52.00,
    "BOVA": 161.00,
    "BOVB": 161.00,
    "BOV1": 161.00,
}

def inferir_tipo(ticker, col_tipo=""):
    t = str(col_tipo).upper().strip()
    if "CALL" in t or t in ("C", "070"):
        return "Call"
    if "PUT" in t or t in ("P", "080"):
        return "Put"
    tk = str(ticker).upper().strip()
    if len(tk) >= 5 and tk[4] in "ABCDEFGHIJKL":
        return "Call"
    if len(tk) >= 5 and tk[4] in "MNOPQRSTUVWX":
        return "Put"
    return "Call"

def extrair_data_nome(nome_arq, fallback):
    m_d = re.search(r"D(\d{2})(\d{2})(\d{4})", nome_arq)
    if m_d:
        return f"{m_d.group(1)}/{m_d.group(2)}/{m_d.group(3)}", f"{m_d.group(3)}{m_d.group(2)}{m_d.group(1)}"
    m_m = re.search(r"M(\d{2})(\d{4})", nome_arq)
    if m_m:
        return f"Mês {m_m.group(1)}/{m_m.group(2)}", f"{m_m.group(2)}{m_m.group(1)}00"
    m_iso = re.search(r"(\d{4})[-_]?(\d{2})[-_]?(\d{2})", nome_arq)
    if m_iso:
        return f"{m_iso.group(3)}/{m_iso.group(2)}/{m_iso.group(1)}", f"{m_iso.group(1)}{m_iso.group(2)}{m_iso.group(3)}"
    return fallback, nome_arq
def ler_arquivo_posicoes(arq, win_ref):
    nome_up = arq.name.upper()
    arq.seek(0)
    raw = arq.read()
    data_label, ordem_chave = extrair_data_nome(nome_up, arq.name)
    reg_win = []

    if nome_up.endswith(".ZIP"):
        with zipfile.ZipFile(io.BytesIO(raw)) as z:
            txts = [f for f in z.namelist() if f.upper().endswith(".TXT")]
            csvs = [f for f in z.namelist() if f.upper().endswith(".CSV")]
            if txts:
                linhas = z.open(txts[0]).read().decode("latin1", errors="ignore").splitlines()
                spots_arq = dict(ATIVOS_BOLSA)
                for linha in linhas:
                    if linha.startswith("00") and len(linha) >= 31:
                        dt = linha[23:31]
                        if dt.isdigit():
                            data_label = f"{dt[6:8]}/{dt[4:6]}/{dt[0:4]}"
                            ordem_chave = dt
                    elif linha.startswith("01") and len(linha) >= 210:
                        tk = linha[12:24].strip().upper()
                        tp_m = linha[24:27].strip()
                        preco = int(linha[108:121]) / 100.0
                        if tp_m == "010" and tk[:4] in spots_arq and preco > 0:
                            spots_arq[tk[:4]] = preco
                for linha in linhas:
                    if not linha.startswith("01") or len(linha) < 210:
                        continue
                    tk = linha[12:24].strip().upper()
                    tp_m = linha[24:27].strip()
                    if tp_m not in ("070", "080"):
                        continue
                    qtd_tit = int(linha[152:170])
                    strike = int(linha[188:201]) / 100.0
                    if qtd_tit <= 0:
                        continue
                    tipo = "Call" if tp_m == "070" else "Put"
                    sinal = 1 if tipo == "Call" else -1
                    pref = tk[:4]
                    if pref in spots_arq and spots_arq[pref] > 0:
                        dist = (strike / spots_arq[pref]) - 1.0
                        if abs(dist) <= 0.085:
                            nivel = int(round((win_ref * (1.0 + dist)) / 250.0)) * 250
                            reg_win.append({"Nivel": nivel, "Saldo": sinal * qtd_tit, "Aberto": qtd_tit, "Tipo": tipo})
            elif csvs:
                raw = z.open(csvs[0]).read()
                nome_up = csvs[0].upper()

    if nome_up.endswith(".CSV"):
        texto = raw.decode("latin1", errors="ignore")
        sep = ";" if texto.count(";") >= texto.count(",") else ","
        linhas_csv = texto.splitlines()
        skip = 0
        for idx, l_txt in enumerate(linhas_csv[:15]):
            lu = l_txt.upper()
            if any(k in lu for k in ("TICKER", "CODIGO", "INSTRUMENTO", "MERCADORIA", "PAPEL")) and any(k in lu for k in ("STRIKE", "EXERCICIO")):
                skip = idx
                break
        df_c = pd.read_csv(io.StringIO(texto), sep=sep, skiprows=skip, decimal=",")
        df_c.columns = [str(c).strip().upper() for c in df_c.columns]
        col_tk = next((c for c in df_c.columns if any(k in c for k in ("TICKER", "CODIGO", "INSTRUMENTO", "PAPEL", "SERIE"))), None)
        col_st = next((c for c in df_c.columns if any(k in c for k in ("STRIKE", "EXERCICIO"))), None)
        col_tp = next((c for c in df_c.columns if any(k in c for k in ("TIPO", "OPCAO", "SIDE"))), "")
        col_oi = next((c for c in df_c.columns if any(k in c for k in ("ABERTO", "OPEN", "CONTRATOS", "QUANTIDADE", "VOLUME", "OI"))), None)
        pref_nome = next((p for p in ATIVOS_BOLSA if p in nome_up), None)

        if col_st:
            for _, row in df_c.iterrows():
                tk = str(row[col_tk]).strip().upper() if col_tk else ""
                val_st = str(row[col_st])
                try:
                    strike = float(val_st.replace(".", "").replace(",", ".")) if "," in val_st else float(val_st)
                except Exception:
                    continue
                if strike <= 0:
                    continue
                qtd = 0
                if col_oi and pd.notna(row[col_oi]):
                    val_oi = str(row[col_oi])
                    try:
                        qtd = int(float(val_oi.replace(".", "").replace(",", ".") if "," in val_oi else val_oi))
                    except Exception:
                        qtd = 0
                if qtd <= 0:
                    continue
                tipo = inferir_tipo(tk, row[col_tp] if col_tp else "")
                sinal = 1 if tipo == "Call" else -1
                pref = tk[:4] if tk[:4] in ATIVOS_BOLSA else pref_nome
                if pref in ATIVOS_BOLSA and not (tk.startswith("DOL") or tk.startswith("WDO")):
                    dist = (strike / ATIVOS_BOLSA[pref]) - 1.0
                    if abs(dist) <= 0.085:
                        nivel = int(round((win_ref * (1.0 + dist)) / 250.0)) * 250
                        reg_win.append({"Nivel": nivel, "Saldo": sinal * qtd, "Aberto": qtd, "Tipo": tipo})

    elif nome_up.endswith(".PDF"):
        reader = PdfReader(io.BytesIO(raw))
        texto_pdf = "\n".join(p.extract_text() or "" for p in reader.pages).upper()
        padrao = re.compile(r"\b([A-Z]{4}[A-X]\d{1,3})\b[^\n]*?(\d{1,4}[.,]\d{2})[^\n]*?(\d[\d.]*)")
        for m in padrao.finditer(texto_pdf):
            tk = m.group(1)
            try:
                strike = float(m.group(2).replace(".", "").replace(",", ".")) if "," in m.group(2) else float(m.group(2))
                qtd = int(m.group(3).replace(".", ""))
            except Exception:
                continue
            if qtd <= 0:
                continue
            tipo = inferir_tipo(tk)
            sinal = 1 if tipo == "Call" else -1
            pref = tk[:4]
            if pref in ATIVOS_BOLSA:
                dist = (strike / ATIVOS_BOLSA[pref]) - 1.0
                if abs(dist) <= 0.085:
                    nivel = int(round((win_ref * (1.0 + dist)) / 250.0)) * 250
                    reg_win.append({"Nivel": nivel, "Saldo": sinal * qtd, "Aberto": qtd, "Tipo": tipo})

    return {
        "data": data_label,
        "ordem": ordem_chave,
        "arquivo": arq.name,
        "win": pd.DataFrame(reg_win, columns=["Nivel", "Saldo", "Aberto", "Tipo"]),
    }
def montar_grafico_e_legenda(df_dia, spot_ref, data_dia, repeticoes_map):
    if df_dia.empty:
        return None, ""
    grp = df_dia.groupby("Nivel").agg(Saldo=("Saldo", "sum"), Aberto=("Aberto", "sum")).sort_index()
    y_lbl = [f"{int(k):,}".replace(",", ".") for k in grp.index]
    spot_idx = int(np.abs(np.array(grp.index) - spot_ref).argmin())
    max_x = max(float(np.percentile(grp["Saldo"].abs(), 92)), 100.0) * 2.25

    anot = []
    for i, val in enumerate(grp["Saldo"].values):
        if val == 0:
            continue
        pos = val > 0
        txt = f"<b>{val/1000:+.1f}k</b>" if abs(val) >= 1000 else f"<b>{val:+.0f}</b>"
        anot.append(
            dict(
                x=val + (max_x * 0.03 if pos else -max_x * 0.03),
                y=i,
                text=txt,
                xanchor="left" if pos else "right",
                yanchor="middle",
                showarrow=False,
                font=dict(size=10, color="#00E676" if pos else "#FF5252"),
            )
        )

    fig = go.Figure(
        go.Bar(
            y=y_lbl,
            x=grp["Saldo"].values,
            orientation="h",
            marker_color=["#00E676" if v >= 0 else "#FF1744" for v in grp["Saldo"].values],
        )
    )
    fig.add_hline(
        y=spot_idx,
        line_dash="dash",
        line_color="#00E5FF",
        line_width=2,
        annotation_text=f"REF: {int(spot_ref):,}".replace(",", "."),
        annotation_position="top left",
        annotation_font=dict(color="#00E5FF", size=11),
    )
    fig.update_layout(
        title=dict(text=f"WIN / IBOV • Dia {data_dia}", font=dict(size=13, color="#FFFFFF")),
        paper_bgcolor="#090C10",
        plot_bgcolor="#0D1117",
        font=dict(color="#F8FAFC", size=11),
        height=580,
        showlegend=False,
        xaxis=dict(range=[-max_x, max_x], gridcolor="#1C2128", zerolinecolor="#475569"),
        yaxis=dict(gridcolor="#1C2128", type="category", tickfont=dict(size=10, color="#FFFFFF")),
        annotations=anot,
        margin=dict(l=72, r=20, t=42, b=22),
    )

    def _fmt_lista(df_sub):
        if df_sub.empty:
            return "nenhum"
        itens = []
        for nv_k, row_k in df_sub.iterrows():
            val_k = float(row_k["Saldo"])
            ab_k = int(row_k["Aberto"])
            nv_txt = f"{int(nv_k):,}".replace(",", ".")
            cor_txt = "#00E676" if val_k >= 0 else "#FF5252"
            sinal_txt = "+" if val_k >= 0 else "-"
            qtd_rep = repeticoes_map.get(int(nv_k), 1)
            marca_rep = f" <i>({qtd_rep} dias)</i>" if qtd_rep > 1 else ""
            itens.append(
                f'<b>{nv_txt}</b> (<span style="color:{cor_txt};">{sinal_txt}{abs(val_k):,.0f}</span> | Real: {ab_k:,}){marca_rep}'.replace(",", ".")
            )
        return " &nbsp;|&nbsp; ".join(itens)

    acima_df = grp[grp.index > spot_ref].copy()
    acima_df["Forca"] = acima_df["Aberto"]
    top3_acima = acima_df.sort_values("Forca", ascending=False).head(3)

    abaixo_df = grp[grp.index < spot_ref].copy()
    abaixo_df["Forca"] = abaixo_df["Aberto"]
    top3_abaixo = abaixo_df.sort_values("Forca", ascending=False).head(3)

    repetidos_dia = sorted(
        [int(nv) for nv in grp.index if repeticoes_map.get(int(nv), 1) > 1],
        key=lambda nv: float(grp.loc[nv, "Aberto"]),
        reverse=True,
    )
    if repetidos_dia:
        rep_txt = " &nbsp;|&nbsp; ".join(
            f"<b>{nv:,}</b> ({repeticoes_map[nv]} dias)".replace(",", ".")
            for nv in repetidos_dia[:6]
        )
    else:
        rep_txt = "nenhum (envie 2 ou mais dias para detectar repetições)"

    legenda = (
        f'<div class="legenda-box">'
        f'<b>Resumo automático (WIN / IBOV — {data_dia}):</b><br>'
        f'• <b>3 maiores acima de REF:</b> {_fmt_lista(top3_acima)}<br>'
        f'• <b>3 maiores abaixo de REF:</b> {_fmt_lista(top3_abaixo)}<br>'
        f'• <span style="color:#FFD600;"><b>Níveis repetidos em mais de 1 dia:</b></span> {rep_txt}<br>'
        f'• <span style="color:#00E676;"><b>Verde (+):</b></span> mais Calls que Puts &nbsp;|&nbsp; '
        f'<span style="color:#FF5252;"><b>Vermelho (-):</b></span> mais Puts que Calls &nbsp;|&nbsp; '
        f'<span style="color:#00E5FF;"><b>Linha azul:</b></span> REF ({int(spot_ref):,}).'.replace(",", ".")
        + '</div>'
    )
    return fig, legenda

def gerar_ntsl_aberto_real(df_base, spot_ref, rep_map, tag_periodo, max_linhas=24):
    if df_base.empty:
        return "// Sem dados suficientes para gerar o indicador."
    grp = df_base.groupby("Nivel").agg(Saldo=("Saldo", "sum"), Aberto=("Aberto", "sum")).reset_index()
    grp = grp[grp["Aberto"] > 0].sort_values("Aberto", ascending=False).head(max_linhas).sort_values("Nivel", ascending=False)
    if grp.empty:
        return "// Nenhum nivel com quantidade real encontrada."
    max_ab = max(float(grp["Aberto"].max()), 1.0)
    linhas_ntsl = ""
    for _, r in grp.iterrows():
        nv = int(r["Nivel"])
        ab = int(r["Aberto"])
        sd = int(r["Saldo"])
        esp = int(np.clip(round((ab / max_ab) * 4), 1, 4))
        est = 0 if esp >= 3 else 1
        cor = "clLime" if sd >= 0 else "clRed"
        lado = "CALLS" if sd >= 0 else "PUTS"
        ab_txt = f"{ab:,}".replace(",", ".")
        sd_txt = f"{sd:+,}".replace(",", ".")
        dias_n = rep_map.get(nv, 1)
        rot = f"{lado} | Aberto Real: {ab_txt} | Saldo: {sd_txt} | {dias_n}d"
        linhas_ntsl += f'    HorizontalLineCustom(Round(({nv}.0 + DeltaPts) / 5) * 5, {cor}, {esp}, {est}, "{rot}", 8, tpTopRight, 0, 0, 0, 900, 1900);\n'

    return (
        "// =========================================================================\n"
        f"// PAINEL POSICOES B3 • WIN / IBOV — VALOR REAL EM ABERTO ({tag_periodo})\n"
        "// =========================================================================\n"
        "input\n"
        "  Abertura_Pregao(0); // Digite a abertura exata ou deixe 0 para manter base\n\n"
        "var\n"
        "  linesDrawn : boolean;\n"
        "  DeltaPts, SpotPlot : float;\n\n"
        "begin\n"
        "  if (Abertura_Pregao > 0) then\n"
        f"    DeltaPts := Abertura_Pregao - {float(spot_ref):.1f}\n"
        "  else\n"
        "    DeltaPts := 0.0;\n\n"
        f"  SpotPlot := Round(({float(spot_ref):.1f} + DeltaPts) / 5) * 5;\n"
        "  Plot(SpotPlot);\n"
        "  SetPlotColor(1, clAqua);\n"
        "  SetPlotWidth(1, 2);\n\n"
        "  if (not linesDrawn) then\n"
        "  begin\n"
        f"{linhas_ntsl}"
        "    linesDrawn := true;\n"
        "  end;\n"
        "end;"
    )
st.title("📊 Leitor Diário de Posições B3 — WIN / IBOV (Até 50 Arquivos)")
st.caption("Suba até 50 arquivos (.ZIP, .CSV ou .PDF) de uma vez. Cada dia gera seu próprio gráfico com legenda simples e o gerador do Profit Pro exibe o valor real em aberto por nível.")

with st.expander("📖 Guia Rápido de Leitura (Calls − Puts • Vários Dias • Toque no 1 Minuto)", expanded=True):
    st.markdown(
        """
<div class="legenda-box" style="margin-top:0; margin-bottom:4px;">
<b>Cada barra mostra o saldo líquido de opções (Calls − Puts) naquela faixa.</b> Ela não separa sozinha quem comprou ou vendeu, então junte cor, posição da linha azul (<b>REF</b>) e reação do candle no Profit Pro:<br><br>
<b>1. O que cada barra indica</b><br>
• <span style="color:#00E676;"><b>Verde grande acima de REF:</b></span> muitas Calls acima do preço — atua como ímã na subida com fluxo e como região de briga/teto se chegar esticado.<br>
• <span style="color:#FF5252;"><b>Vermelha grande abaixo de REF:</b></span> muitas Puts abaixo do preço — atua como suporte se houver absorção, mas acelera a queda se perdida com candle cheio e agressão vendedora.<br>
• <span style="color:#FFD600;"><b>Cor invertida (vermelha acima ou verde abaixo de REF):</b></span> proteção ou aposta contra o movimento; se perder força ao tocar, favorece volta para perto de <b>REF</b>.<br>
• <b>Faixa quase vazia entre barras grandes:</b> pouca trava de opções — ao romper uma barra forte, o preço tende a andar mais rápido até a próxima barra grande.<br><br>
<b>2. Comparando vários dias seguidos (Dia 1, Dia 2, Dia 3...)</b><br>
• <b>Nível crescendo dia após dia:</b> faixa institucional forte — vale marcar como linha fixa no Profit Pro.<br>
• <b>Nível que encolheu ou sumiu:</b> posição desmontada ou rolada; perde força como teto ou piso.<br>
• <b>Nível novo longe de REF:</b> novo alvo ou nova proteção montada naquele pregão.<br><br>
<b>3. Validação no toque (1 minuto do Profit Pro)</b><br>
• <b>Rejeição (pavio + agressão contrária):</b> favorece reversão/realização de volta para a faixa anterior.<br>
• <b>Rompimento (fechamento fora + agressão a favor):</b> evite ir contra; o nível tende a virar apoio até a próxima barra grande.<br>
• <b>Cruzou devagar e sem volume:</b> trate como ruído e aguarde confirmação clara no candle (no <code>.CSV</code> de Posições em Aberto entra o estoque real em aberto; no <code>COTAHIST .ZIP</code> entra a quantidade real de títulos negociados).
</div>
""",
        unsafe_allow_html=True,
    )

win_ref = st.number_input("Referência WIN / IBOV (Pts)", value=163550, step=50)

arquivos = st.file_uploader(
    "Selecione até 50 arquivos de posições em aberto ou negócios da B3 (.ZIP, .CSV ou .PDF):",
    type=["zip", "csv", "pdf"],
    accept_multiple_files=True,
    key="up_50_posicoes",
)

if arquivos:
    if len(arquivos) > 50:
        st.warning(f"Foram enviados {len(arquivos)} arquivos; os 50 primeiros serão processados.")
        arquivos = arquivos[:50]

    por_dia = {}
    for arq in arquivos:
        item = ler_arquivo_posicoes(arq, win_ref)
        chave = item["data"]
        if chave not in por_dia:
            por_dia[chave] = {
                "data": item["data"],
                "ordem": item["ordem"],
                "arquivos": [item["arquivo"]],
                "win": [item["win"]] if not item["win"].empty else [],
            }
        else:
            por_dia[chave]["arquivos"].append(item["arquivo"])
            if not item["win"].empty:
                por_dia[chave]["win"].append(item["win"])

    dias_ordenados = sorted(por_dia.values(), key=lambda x: x["ordem"])

    rep_win = {}
    todos_dfs = []
    for bloco in dias_ordenados:
        if bloco["win"]:
            df_tmp_w = pd.concat(bloco["win"], ignore_index=True)
            todos_dfs.append(df_tmp_w)
            grp_tmp_w = df_tmp_w.groupby("Nivel")["Aberto"].sum()
            for nv in grp_tmp_w[grp_tmp_w > 0].index:
                rep_win[int(nv)] = rep_win.get(int(nv), 0) + 1

    st.success(f"{len(arquivos)} arquivo(s) lido(s) e organizado(s) em {len(dias_ordenados)} dia(s).")

      por_dia = {}
    for pos_envio, arq in enumerate(arquivos):
        item = ler_arquivo_posicoes(arq, win_ref)
        chave = item["data"]
        tem_data_num = item["ordem"].isdigit()
        chave_ordem = (1, int(item["ordem"]), pos_envio) if tem_data_num else (2, pos_envio, 0)
        if chave not in por_dia:
            por_dia[chave] = {
                "data": item["data"],
                "ordem": chave_ordem,
                "arquivos": [item["arquivo"]],
                "win": [item["win"]] if not item["win"].empty else [],
            }
        else:
            if chave_ordem > por_dia[chave]["ordem"]:
                por_dia[chave]["ordem"] = chave_ordem
            por_dia[chave]["arquivos"].append(item["arquivo"])
            if not item["win"].empty:
                por_dia[chave]["win"].append(item["win"])

    dias_ordenados = sorted(por_dia.values(), key=lambda x: x["ordem"], reverse=True)

    rep_win = {}
    todos_dfs = []
    for bloco in dias_ordenados:
        if bloco["win"]:
            df_tmp_w = pd.concat(bloco["win"], ignore_index=True)
            todos_dfs.append(df_tmp_w)
            grp_tmp_w = df_tmp_w.groupby("Nivel")["Aberto"].sum()
            for nv in grp_tmp_w[grp_tmp_w > 0].index:
                rep_win[int(nv)] = rep_win.get(int(nv), 0) + 1

    st.success(f"{len(arquivos)} arquivo(s) lido(s) e organizado(s) em {len(dias_ordenados)} dia(s) (mais recente primeiro).")

    for idx_dia, bloco in enumerate(dias_ordenados):
        rotulo_dia = "D0 (Mais recente)" if idx_dia == 0 else f"D-{idx_dia}"
        st.markdown(f"### {rotulo_dia}: {bloco['data']} — {', '.join(bloco['arquivos'])}")
        df_w = pd.concat(bloco["win"], ignore_index=True) if bloco["win"] else pd.DataFrame(columns=["Nivel", "Saldo", "Aberto", "Tipo"])
        fig_w, leg_w = montar_grafico_e_legenda(df_w, win_ref, bloco["data"], rep_win)
        if fig_w is not None:
            st.plotly_chart(fig_w, use_container_width=True, key=f"pos_win_{idx_dia}")
            st.markdown(leg_w, unsafe_allow_html=True)
        else:
            st.info("Sem séries de opções de ações/IBOV neste dia.")


    st.markdown("### 📟 GERADOR DE INDICADOR PROFIT PRO — VALOR REAL EM ABERTO (WIN / IBOV)")
    opcoes_ntsl = ["Consolidado (Todos os dias enviados)"] + [f"{b['data']}" for b in dias_ordenados]
    escolha_dia = st.selectbox("Escolha qual base exportar para o Profit Pro:", opcoes_ntsl)
    if escolha_dia.startswith("Consolidado"):
        df_export = pd.concat(todos_dfs, ignore_index=True) if todos_dfs else pd.DataFrame(columns=["Nivel", "Saldo", "Aberto", "Tipo"])
        tag_exp = f"{len(dias_ordenados)}_DIAS"
    else:
        bloco_sel = next(b for b in dias_ordenados if b["data"] == escolha_dia)
        df_export = pd.concat(bloco_sel["win"], ignore_index=True) if bloco_sel["win"] else pd.DataFrame(columns=["Nivel", "Saldo", "Aberto", "Tipo"])
        tag_exp = escolha_dia.replace("/", "-")

    codigo_ntsl = gerar_ntsl_aberto_real(df_export, win_ref, rep_win, tag_exp)
    st.download_button(
        "📥 Baixar Indicador WIN — Valor Real em Aberto (.txt)",
        codigo_ntsl,
        f"WIN_Aberto_Real_{tag_exp}_Profit.txt",
        "text/plain",
        key="dl_aberto_real_win",
    )
    st.code(codigo_ntsl, language="text")
else:
    st.info("Envie de 1 a 50 arquivos (.ZIP, .CSV ou .PDF) acima para gerar os gráficos diários e o indicador com o valor real em aberto.")
