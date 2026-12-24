FROM nginx:1.27-alpine

COPY nginx.conf /etc/nginx/conf.d/default.conf
COPY index.html /usr/share/nginx/html/index.html
COPY login.html /usr/share/nginx/html/login.html
COPY app.js /usr/share/nginx/html/app.js
COPY login.js /usr/share/nginx/html/login.js
COPY auth-guard.js /usr/share/nginx/html/auth-guard.js
COPY styles.css /usr/share/nginx/html/styles.css
COPY auth.css /usr/share/nginx/html/auth.css

EXPOSE 80
