FROM node:22-alpine AS build
WORKDIR /web
COPY web/package.json web/package-lock.json ./
RUN npm ci --no-audit --no-fund
COPY web/ ./
RUN npm run build

FROM nginxinc/nginx-unprivileged:1.31-alpine
# Security fixes that are newer than the base image.
USER root
RUN apk upgrade --no-cache
USER 101
ENV GATEWAY_URL=http://gateway:8000 NGINX_ENTRYPOINT_LOCAL_RESOLVERS=1
COPY web/nginx.conf.template /etc/nginx/templates/default.conf.template
COPY --from=build /web/dist /usr/share/nginx/html
EXPOSE 8080
HEALTHCHECK --interval=15s --timeout=3s CMD wget -qO- http://127.0.0.1:8080/healthz || exit 1
