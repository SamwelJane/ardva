# The React app served by nginx, which also forwards /api and /platform to the API.
FROM node:22-slim AS build
WORKDIR /web
COPY frontend/package.json ./
RUN npm install --no-audit --no-fund
COPY frontend/ ./
RUN npm run build

FROM nginx:1.30-alpine
# Security updates published since the base image was built.
RUN apk upgrade --no-cache
COPY deploy/nginx/ardva.conf /etc/nginx/conf.d/default.conf
COPY --from=build /web/dist /usr/share/nginx/html
