# One login and one database per service. Safe to run again.
# Each login has its own password, passed in as PW_<database>.
set -eu
for name in $DATABASES; do
  password="$(printenv "PW_$name")"
  psql -v ON_ERROR_STOP=1 -v name="$name" -v password="$password" <<'SQL'
SELECT format('CREATE ROLE %I LOGIN', :'name') WHERE NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = :'name') \gexec
ALTER ROLE :"name" PASSWORD :'password';
GRANT :"name" TO CURRENT_USER WITH SET TRUE, INHERIT TRUE;
SELECT format('CREATE DATABASE %I OWNER %I', :'name', :'name') WHERE NOT EXISTS (SELECT 1 FROM pg_database WHERE datname = :'name') \gexec
REVOKE CONNECT ON DATABASE :"name" FROM PUBLIC;
SQL
  # Azure keeps the public schema under its own role, so the owner needs an explicit grant.
  echo 'GRANT USAGE, CREATE ON SCHEMA public TO :"name";' | psql -d "$name" -v ON_ERROR_STOP=1 -v name="$name"
  echo "ready: $name"
done
