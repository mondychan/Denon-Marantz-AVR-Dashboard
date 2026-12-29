# ============================================================
# Stage 1: Build frontend
# ============================================================
FROM --platform=$BUILDPLATFORM node:22-alpine AS frontend-build
WORKDIR /build
COPY frontend/package.json frontend/package-lock.json* ./
RUN npm ci --no-audit --no-fund
COPY frontend/ ./
RUN npm run build

# ============================================================
# Stage 2: Production image
# ============================================================
FROM --platform=$BUILDPLATFORM eclipse-temurin:21-jdk AS keys-build
WORKDIR /build
ADD --checksum=sha256:1b6a1ae2e088c7821256c71e1e5df7b0d0b1e4ed397bede779bfe116754895ac https://dl.google.com/dl/android/maven2/com/android/tools/r8/9.6.3/r8-9.6.3.jar r8.jar
ADD --checksum=sha256:84072541cbb711eff89f7277100ff854929a446dba7ceb1b195c340e0b4fd3cb https://repo.maven.apache.org/maven2/com/google/android/android/4.1.1.4/android-4.1.1.4.jar android.jar
COPY android-helper/*.java ./
RUN javac --release 8 -cp android.jar *.java && java -cp r8.jar com.android.tools.r8.D8 --min-api 23 --output keys.jar *.class

FROM python:3.13-slim AS production
WORKDIR /app

# Create non-root user
RUN useradd -r -s /bin/false appuser
RUN apt-get update \
    && apt-get install -y --no-install-recommends android-tools-adb \
    && rm -rf /var/lib/apt/lists/*
RUN mkdir -p /data/androidtv /data/adb && chown -R appuser /data

# Install Python dependencies
COPY backend/requirements.txt .
RUN pip install --no-cache-dir --no-compile --require-hashes -r requirements.txt

# Copy backend code
COPY backend/ .
COPY --from=keys-build /build/keys.jar /app/androidtv/keys.jar

# Copy built frontend
COPY --from=frontend-build /build/dist /app/static

# Environment
ENV STATIC_DIR=/app/static
ENV PYTHONUNBUFFERED=1
ENV DENON_DASHBOARD_PORT=8080

EXPOSE 8080

# Switch to non-root user
USER appuser

HEALTHCHECK --interval=30s --timeout=3s --start-period=10s --retries=3 \
  CMD python -c "import urllib.request; urllib.request.urlopen('http://localhost:${DENON_DASHBOARD_PORT:-8080}/api/v1/health')" || exit 1

ARG REVISION=dev
ENV DASHBOARD_REVISION=$REVISION
CMD ["sh", "-c", "exec uvicorn main:app --host 0.0.0.0 --port ${DENON_DASHBOARD_PORT} --log-level info"]
