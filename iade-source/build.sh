#!/bin/sh
# Arayüzü değiştirirsen yeniden derle (Node.js gerekir):  npx esbuild@0.24.2 frontend/app.jsx --outfile=static/app.js --target=es2019 --minify
npx esbuild@0.24.2 frontend/app.jsx --outfile=static/app.js --target=es2019 --minify
