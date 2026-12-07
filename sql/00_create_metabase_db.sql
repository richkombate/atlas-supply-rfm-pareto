-- =============================================================================
-- Base applicative de Metabase (questions, dashboards, utilisateurs).
-- Stocker Metabase dans PostgreSQL (au lieu du H2 embarqué) rend la configuration
-- persistante dans le volume `pg_data` et robuste aux redémarrages.
-- Exécuté une seule fois, au premier démarrage du conteneur postgres.
-- =============================================================================
SELECT 'CREATE DATABASE metabase_app'
WHERE NOT EXISTS (SELECT FROM pg_database WHERE datname = 'metabase_app')\gexec
