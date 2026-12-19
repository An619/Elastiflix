FROM node:22-alpine

WORKDIR /app

COPY package*.json ./

RUN npm ci

COPY . .

# node in node:22-alpine (verified in CI).
USER 1000

EXPOSE 17700

CMD ["npm", "run", "dev"]
