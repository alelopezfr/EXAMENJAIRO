import pandas as pd
import plotly.express as px
import requests
import streamlit as st

# Paleta del curso
COLOR_CONTEXTO = "#B9C3D1"
COLOR_DESTACADO = "#1C4C9A"
PALETA_CATEGORIAS = ["#1C4C9A", "#009E73", "#E69F00", "#56B4E9", "#0072B2", "#B9C3D1"]

st.set_page_config(
    page_title="Mercado Cripto con CoinGecko",
    layout="wide",
)

st.title("Panorama de Criptomonedas: Liquidez, Tamaño y Variación")
st.caption("Fuente: CoinGecko API (`/coins/markets`) | Datos actualizados en caché")

# 1. Validación del token (sin tronar)
try:
    token = st.secrets["mi_token"]
except Exception:
    token = None

if not token or str(token).strip() in ("", "AQUI_VA_TU_TOKEN"):
    st.error(
        "Falta configurar `mi_token` en `.streamlit/secrets.toml` (en local) "
        "o en **Secrets** de Streamlit Cloud."
    )
    st.stop()


@st.cache_data(ttl=600, show_spinner="Consultando datos de CoinGecko...")
def cargar_mercados(api_key: str, vs_currency: str) -> tuple[pd.DataFrame | None, str | None]:
    url = "https://api.coingecko.com/api/v3/coins/markets"
    params = {
        "vs_currency": vs_currency,
        "order": "market_cap_desc",
        "per_page": 250,
        "page": 1,
        "sparkline": "false",
        "price_change_percentage": "24h,7d",
    }
    headers = {"x-cg-demo-api-key": api_key.strip()}

    try:
        resp = requests.get(url, params=params, headers=headers, timeout=15)
    except requests.RequestException as exc:
        return None, f"No fue posible conectar con CoinGecko: {exc}"

    if resp.status_code == 401 or resp.status_code == 403:
        return None, "La API rechazó el token (revisa que tu llave Demo de CoinGecko sea válida)."
    if resp.status_code == 429:
        return None, "CoinGecko limitó temporalmente las peticiones (límite de tasa alcanzado). Espera un minuto."
    if resp.status_code != 200:
        return None, f"La API respondió con error HTTP {resp.status_code}."

    try:
        data = resp.json()
    except ValueError:
        return None, "La respuesta de CoinGecko no vino en formato JSON válido."

    if not isinstance(data, list) or len(data) == 0:
        return None, "La API devolvió una lista vacía de criptomonedas."

    df = pd.DataFrame(data)
    columnas_necesarias = [
        "id",
        "name",
        "symbol",
        "current_price",
        "market_cap",
        "total_volume",
        "price_change_percentage_24h",
        "last_updated",
    ]
    for col in columnas_necesarias:
        if col not in df.columns:
            return None, f"Falta la columna esperada '{col}' en la respuesta de la API."

    df = df.dropna(subset=["market_cap", "total_volume", "current_price", "price_change_percentage_24h"]).copy()

    # Crear variable categórica con 4 grupos claros según capitalización de mercado
    def clasificar_tamano(cap: float) -> str:
        if cap >= 10_000_000_000:
            return "Mega Cap (>=10B)"
        if cap >= 1_000_000_000:
            return "Large Cap (1B–10B)"
        if cap >= 100_000_000:
            return "Mid Cap (100M–1B)"
        return "Small Cap (<100M)"

    df["segmento_cap"] = df["market_cap"].apply(clasificar_tamano)
    df["tendencia_24h"] = df["price_change_percentage_24h"].apply(
        lambda x: "Alza 24h (>0%)" if x > 0 else ("Baja 24h (<0%)" if x < 0 else "Sin cambio (0%)")
    )
    df["fecha_actualizacion"] = pd.to_datetime(df["last_updated"], errors="coerce")
    df = df.dropna(subset=["fecha_actualizacion"])

    if len(df) < 200:
        return None, f"Tras limpiar datos nulos quedaron {len(df)} registros (se requieren al menos 200)."

    return df, None


# Barra lateral: controles funcionales
st.sidebar.header("Controles del tablero")

moneda = st.sidebar.selectbox(
    "Moneda de referencia",
    options=["usd", "mxn", "eur"],
    index=0,
    help="Cambia la moneda en que se expresan precios, capitalización y volumen.",
)
unidad_moneda = moneda.upper()

df_raw, error_msg = cargar_mercados(token, moneda)
if error_msg or df_raw is None:
    st.error(error_msg or "Ocurrió un error inesperado al cargar los datos.")
    st.stop()

segmentos_disponibles = ["Mega Cap (>=10B)", "Large Cap (1B–10B)", "Mid Cap (100M–1B)", "Small Cap (<100M)"]
segmentos_sel = st.sidebar.multiselect(
    "Segmentos de capitalización",
    options=segmentos_disponibles,
    default=segmentos_disponibles,
)

min_var = float(df_raw["price_change_percentage_24h"].min())
max_var = float(df_raw["price_change_percentage_24h"].max())
rango_var = st.sidebar.slider(
    "Variación en 24 horas (%)",
    min_value=round(min_var, 2),
    max_value=round(max_var, 2),
    value=(round(min_var, 2), round(max_var, 2)),
    step=0.5,
)

df = df_raw[
    (df_raw["segmento_cap"].isin(segmentos_sel))
    & (df_raw["price_change_percentage_24h"] >= rango_var[0])
    & (df_raw["price_change_percentage_24h"] <= rango_var[1])
].copy()

if df.empty:
    st.warning("No hay criptomonedas que cumplan con los filtros seleccionados. Amplía el rango o selecciona más segmentos.")
    st.stop()

# Indicadores superiores (st.metric)
c1, c2, c3 = st.columns(3)
c1.metric("Activos visibles", f"{len(df):,}")
c2.metric(f"Capitalización total ({unidad_moneda})", f"{df['market_cap'].sum():,.0f} {unidad_moneda}")
c3.metric("Variación promedio 24h (%)", f"{df['price_change_percentage_24h'].mean():.2f}%")

st.divider()

# Fila 1: Distribución y Comparación
col_izq, col_der = st.columns(2)

with col_izq:
    # Pregunta: ¿Cómo se reparten los valores? ¿Hay casos extremos?
    fig_dist = px.histogram(
        df,
        x="price_change_percentage_24h",
        nbins=30,
        title="La mayoría de las monedas se concentran cerca de 0%, con colas extremas en 24 h",
        labels={
            "price_change_percentage_24h": "Variación porcentual en 24 horas (%)",
            "count": "Cantidad de criptomonedas (monedas)",
        },
        color_discrete_sequence=[COLOR_DESTACADO],
    )
    fig_dist.update_layout(showlegend=False)
    st.plotly_chart(fig_dist, use_container_width=True)

with col_der:
    # Pregunta: ¿Qué grupo tiene más? ¿Cuál se comporta distinto?
    df_comp = (
        df.groupby("segmento_cap", as_index=False)["total_volume"]
        .median()
        .sort_values("total_volume", ascending=True)
    )
    fig_comp = px.bar(
        df_comp,
        x="total_volume",
        y="segmento_cap",
        orientation="h",
        title="Los segmentos de mayor capitalización concentran la mediana más alta de volumen",
        labels={
            "total_volume": f"Mediana de volumen diario ({unidad_moneda})",
            "segmento_cap": "Segmento de capitalización",
        },
        color="segmento_cap",
        color_discrete_sequence=PALETA_CATEGORIAS,
    )
    fig_comp.update_layout(showlegend=False)
    st.plotly_chart(fig_comp, use_container_width=True)

# Fila 2: Relación y Evolución (agrupación temporal / secuencia de activos por corte de reporte)
col_izq2, col_der2 = st.columns(2)

with col_izq2:
    # Pregunta: ¿Estas dos variables se mueven juntas?
    fig_rel = px.scatter(
        df,
        x="market_cap",
        y="total_volume",
        color="segmento_cap",
        hover_name="name",
        log_x=True,
        log_y=True,
        title="A mayor capitalización de mercado, el volumen diario tiende a crecer de forma sostenida",
        labels={
            "market_cap": f"Capitalización de mercado, escala log ({unidad_moneda})",
            "total_volume": f"Volumen operado en 24 h, escala log ({unidad_moneda})",
            "segmento_cap": "Segmento",
        },
        color_discrete_sequence=PALETA_CATEGORIAS,
    )
    fig_rel.update_layout(showlegend=True, legend_title_text="Segmento")
    st.plotly_chart(fig_rel, use_container_width=True)

with col_der2:
    # Pregunta: ¿Cómo cambió esto con el tiempo? (variación promedio por corte temporal de actualización)
    df_ev = (
        df.set_index("fecha_actualizacion")
        .resample("15min")["price_change_percentage_24h"]
        .mean()
        .dropna()
        .reset_index()
    )
    if len(df_ev) < 2:
        # Si todos los registros caen en el mismo corte de 15 min, mostramos evolución acumulada por rango de mercado (top 1 a 250)
        df_orden = df.sort_values("market_cap", ascending=False).reset_index(drop=True)
        df_orden["bloque_ranking"] = (df_orden.index // 25) + 1
        df_ev_alt = (
            df_orden.groupby("bloque_ranking", as_index=False)["price_change_percentage_24h"]
            .mean()
        )
        df_ev_alt["etiqueta_bloque"] = "Top " + ((df_ev_alt["bloque_ranking"] - 1) * 25 + 1).astype(str) + "–" + (df_ev_alt["bloque_ranking"] * 25).astype(str)
        fig_ev = px.line(
            df_ev_alt,
            x="etiqueta_bloque",
            y="price_change_percentage_24h",
            markers=True,
            title="El desempeño promedio en 24 h varía según el tramo de ranking de mercado",
            labels={
                "etiqueta_bloque": "Tramo de ranking por capitalización (posiciones)",
                "price_change_percentage_24h": "Variación promedio en 24 horas (%)",
            },
            color_discrete_sequence=[COLOR_DESTACADO],
        )
        fig_ev.update_layout(showlegend=False)
    else:
        fig_ev = px.line(
            df_ev,
            x="fecha_actualizacion",
            y="price_change_percentage_24h",
            markers=True,
            title="La variación promedio en 24 h muestra fluctuaciones entre cortes de actualización",
            labels={
                "fecha_actualizacion": "Marca de tiempo de actualización (hora)",
                "price_change_percentage_24h": "Variación promedio en 24 horas (%)",
            },
            color_discrete_sequence=[COLOR_DESTACADO],
        )
        fig_ev.update_layout(showlegend=False)

    st.plotly_chart(fig_ev, use_container_width=True)