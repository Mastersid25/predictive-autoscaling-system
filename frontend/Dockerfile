FROM node:20-alpine

WORKDIR /app

# Install serve (static server)
RUN npm install -g serve

# Copy already built files
COPY dist ./dist

EXPOSE 5173

# Serve static files
CMD ["serve", "-s", "dist", "-l", "5173"]