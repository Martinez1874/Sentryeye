FROM python:3.12-alpine
RUN apk add --no-cache openssl tzdata
WORKDIR /app
COPY centryeye /app/centryeye
ENV PYTHONUNBUFFERED=1 DATA_DIR=/data HTTP_PORT=8787 PUBLIC_PORT=6333
EXPOSE 6333 8787
# 6333: todo (Internet y casa). 8787: solo red de casa, para que la app del móvil encuentre el servidor
HEALTHCHECK --interval=10s --start-period=5s --timeout=5s CMD wget -qO- http://127.0.0.1:8787/health || exit 1
CMD ["python", "-m", "centryeye"]
