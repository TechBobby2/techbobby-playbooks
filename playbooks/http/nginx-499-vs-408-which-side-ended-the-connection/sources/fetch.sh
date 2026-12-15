#!/bin/sh
# Fetch the files whose lines the playbook quotes, at the tag the article names, into the two
# directories probes/06_literature.py reads: nginx-src/ and docs/. The status registry is read
# live by that probe, so it is not fetched here.
set -e
tag=release-1.27.3
base=https://raw.githubusercontent.com/nginx/nginx/$tag/src/http
mkdir -p nginx-src docs

cd nginx-src
curl -sS -o ngx_http_request.h          "$base/ngx_http_request.h"
curl -sS -o ngx_http_request.c          "$base/ngx_http_request.c"
curl -sS -o ngx_http_request_body.c     "$base/ngx_http_request_body.c"
curl -sS -o ngx_http_upstream.c         "$base/ngx_http_upstream.c"
curl -sS -o ngx_http_special_response.c "$base/ngx_http_special_response.c"
curl -sS -o ngx_http_core_module.c      "$base/ngx_http_core_module.c"
curl -sS -o ngx_http_v2.c               "$base/v2/ngx_http_v2.c"
curl -sS -o rfc9110.txt  https://www.rfc-editor.org/rfc/rfc9110.txt
curl -sS -o rfc9112.txt  https://www.rfc-editor.org/rfc/rfc9112.txt

cd ../docs
curl -sS -o core.html    https://nginx.org/en/docs/http/ngx_http_core_module.html
curl -sS -o proxymod.html https://nginx.org/en/docs/http/ngx_http_proxy_module.html
