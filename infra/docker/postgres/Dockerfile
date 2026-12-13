# PostGIS + pgvector: no official image ships both. Used by compose and testcontainers.
# Extensions are created by the Alembic migration, not here, so RDS behaves the same way.
# See ADR-005 for why this is not based on postgis/postgis.
FROM postgres:16-bookworm
RUN apt-get update \
 && apt-get install -y --no-install-recommends postgresql-16-postgis-3 postgresql-16-pgvector \
 && rm -rf /var/lib/apt/lists/*
