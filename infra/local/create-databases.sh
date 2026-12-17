#!/bin/sh
# One database and one login per service; no login can connect to another service's database.
set -eu
for name in identity patient doctor_staff appointment emr lab pharmacy billing bed_ward notification agents; do
  psql -v ON_ERROR_STOP=1 -U postgres -v name="$name" -v password="$POSTGRES_PASSWORD" <<'SQL'
CREATE ROLE :"name" LOGIN PASSWORD :'password';
CREATE DATABASE :"name" OWNER :"name";
REVOKE CONNECT ON DATABASE :"name" FROM PUBLIC;
SQL
done
