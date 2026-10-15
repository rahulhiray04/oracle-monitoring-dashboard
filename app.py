import streamlit as st
import pandas as pd

st.set_page_config(
    page_title="Oracle Monitoring Dashboard",
    page_icon="📊",
    layout="wide"
)

st.title("📊 Oracle Monitoring Dashboard")

st.caption("Database and Server Monitoring Console")

# Refresh button
if st.button("🔄 Refresh Dashboard"):
    st.rerun()

# ------------------------------------------------------
# DATABASE 1
# ------------------------------------------------------

st.subheader("Database 1")

col1, col2, col3, col4 = st.columns(4)

with col1:
    st.metric("Status", "🟢 ONLINE")

with col2:
    st.metric("Active Sessions", 28)

with col3:
    st.metric("Blocking Sessions", 2)

with col4:
    st.metric("Tablespace Usage", "76%")


# ------------------------------------------------------
# DATABASE 2
# ------------------------------------------------------

st.subheader("Database 2")

col1, col2, col3, col4 = st.columns(4)

with col1:
    st.metric("Status", "🟢 ONLINE")

with col2:
    st.metric("Active Sessions", 17)

with col3:
    st.metric("Blocking Sessions", 0)

with col4:
    st.metric("Tablespace Usage", "54%")


# ------------------------------------------------------
# Long Running SQL
# ------------------------------------------------------

st.divider()

st.subheader("Long Running Queries")

data = {
    "Database": ["DB1", "DB1", "DB2"],
    "SID": [101, 205, 309],
    "Username": ["APP_USER", "BATCH_USER", "REPORT_USER"],
    "Runtime (Min)": [35, 18, 12]
}

df = pd.DataFrame(data)

st.dataframe(
    df,
    use_container_width=True
)


# ------------------------------------------------------
# Server Monitoring
# ------------------------------------------------------

st.divider()

st.subheader("Linux Server Monitoring")

col1, col2, col3, col4 = st.columns(4)

with col1:
    st.metric("CPU", "43%")

with col2:
    st.metric("Memory", "62%")

with col3:
    st.metric("Disk", "78%")

with col4:
    st.metric("Load Average", "1.2")