# Deployment Guide

Quick guide to deploy the DL OCR Extractor in various environments.

## 🚀 Quick Deploy

### Option 1: Docker (Recommended)

```bash
# 1. Clone repository
git clone <repo-url>
cd dl

# 2. Create environment file
cp .env.example .env
# Edit .env with your settings

# 3. Start with Docker Compose
docker-compose up -d

# 4. Access application
open http://localhost:8501
```

### Option 2: Local Python

```bash
# 1. Create virtual environment
python3 -m venv venv
source venv/bin/activate  # Windows: venv\Scripts\activate

# 2. Install dependencies
pip install -r requirements.txt

# 3. Create environment file
cp .env.example .env

# 4. Run application
streamlit run app_streamlit.py
```

## 🔧 Configuration

### Environment Variables

Copy [.env.example](.env.example) to `.env` and customize:

```bash
# Application
ENVIRONMENT=production
LOG_LEVEL=INFO

# Security
MAX_FILE_SIZE_MB=10

# OCR
USE_EASYOCR=true
EASYOCR_GPU=false
OCR_TIMEOUT_SECONDS=60

# Processing
ENABLE_VISUALIZATION=true
MAX_WORKERS=4
```

### Production Settings

For production deployment, set:

```bash
ENVIRONMENT=production
DEBUG=false
LOG_LEVEL=WARNING
SAVE_PREPROCESSING_STEPS=false
```

## 🏭 Production Deployment

### AWS EC2 / VM

```bash
# 1. Connect to server
ssh user@your-server

# 2. Install Docker
curl -fsSL https://get.docker.com -o get-docker.sh
sudo sh get-docker.sh
sudo usermod -aG docker $USER

# 3. Install Docker Compose
sudo curl -L "https://github.com/docker/compose/releases/latest/download/docker-compose-$(uname -s)-$(uname -m)" -o /usr/local/bin/docker-compose
sudo chmod +x /usr/local/bin/docker-compose

# 4. Clone and deploy
git clone <repo-url>
cd dl
cp .env.example .env
vi .env  # Configure for production
docker-compose up -d

# 5. Set up nginx reverse proxy (optional)
sudo apt install nginx
sudo vi /etc/nginx/sites-available/dl-ocr
# See nginx configuration below
```

### Nginx Configuration

```nginx
server {
    listen 80;
    server_name your-domain.com;

    location / {
        proxy_pass http://localhost:8501;
        proxy_http_version 1.1;
        proxy_set_header Upgrade $http_upgrade;
        proxy_set_header Connection "upgrade";
        proxy_set_header Host $host;
        proxy_set_header X-Real-IP $remote_addr;
        proxy_set_header X-Forwarded-For $proxy_add_x_forwarded_for;
        proxy_set_header X-Forwarded-Proto $scheme;
    }
}
```

### Systemd Service (Alternative to Docker)

Create `/etc/systemd/system/dl-ocr.service`:

```ini
[Unit]
Description=DL OCR Extractor
After=network.target

[Service]
Type=simple
User=dluser
WorkingDirectory=/opt/dl-ocr
Environment="PATH=/opt/dl-ocr/venv/bin"
ExecStart=/opt/dl-ocr/venv/bin/streamlit run app_streamlit.py --server.port=8501
Restart=always
RestartSec=10

[Install]
WantedBy=multi-user.target
```

Enable and start:

```bash
sudo systemctl enable dl-ocr
sudo systemctl start dl-ocr
sudo systemctl status dl-ocr
```

## ☸️ Kubernetes Deployment

### Basic Deployment

```yaml
# deployment.yaml
apiVersion: apps/v1
kind: Deployment
metadata:
  name: dl-ocr
spec:
  replicas: 3
  selector:
    matchLabels:
      app: dl-ocr
  template:
    metadata:
      labels:
        app: dl-ocr
    spec:
      containers:
      - name: dl-ocr
        image: your-registry/dl-ocr:latest
        ports:
        - containerPort: 8501
        env:
        - name: ENVIRONMENT
          value: "production"
        - name: LOG_LEVEL
          value: "INFO"
        resources:
          requests:
            memory: "1Gi"
            cpu: "500m"
          limits:
            memory: "2Gi"
            cpu: "2000m"
        volumeMounts:
        - name: output
          mountPath: /app/output
      volumes:
      - name: output
        persistentVolumeClaim:
          claimName: dl-ocr-output

---
apiVersion: v1
kind: Service
metadata:
  name: dl-ocr-service
spec:
  type: LoadBalancer
  selector:
    app: dl-ocr
  ports:
  - port: 80
    targetPort: 8501
```

Deploy:

```bash
kubectl apply -f deployment.yaml
kubectl get pods
kubectl get svc dl-ocr-service
```

## 🔒 Security Checklist

Before deploying to production:

- [ ] Change default passwords/secrets in `.env`
- [ ] Enable HTTPS (use Let's Encrypt)
- [ ] Configure firewall rules (allow only 80/443)
- [ ] Set up fail2ban for SSH protection
- [ ] Enable Docker security scanning
- [ ] Configure log rotation
- [ ] Set up automated backups
- [ ] Enable monitoring and alerting
- [ ] Review and restrict file permissions
- [ ] Enable rate limiting (via nginx)

## 📊 Monitoring

### Health Check

```bash
# Docker
docker-compose ps
docker-compose logs -f

# Check application health
curl http://localhost:8501/_stcore/health
```

### Logs

```bash
# Application logs
tail -f logs/streamlit_app.log

# Docker logs
docker-compose logs -f dl-ocr-web

# Systemd logs
sudo journalctl -u dl-ocr -f
```

### Metrics

Add to your monitoring stack:

```yaml
# prometheus.yml
scrape_configs:
  - job_name: 'dl-ocr'
    static_configs:
      - targets: ['localhost:8501']
```

## 🔄 Updates and Maintenance

### Updating the Application

```bash
# Docker deployment
git pull
docker-compose build
docker-compose up -d

# Local deployment
git pull
source venv/bin/activate
pip install -r requirements.txt
sudo systemctl restart dl-ocr
```

### Backup Strategy

```bash
# Backup script
#!/bin/bash
DATE=$(date +%Y%m%d_%H%M%S)
tar -czf backup_${DATE}.tar.gz output/ logs/ .env
# Upload to S3 or backup server
```

Schedule with cron:

```bash
# Daily backup at 2 AM
0 2 * * * /opt/dl-ocr/backup.sh
```

## 🐛 Troubleshooting

### Application Won't Start

```bash
# Check Docker logs
docker-compose logs dl-ocr-web

# Check disk space
df -h

# Check memory
free -h

# Rebuild containers
docker-compose down
docker-compose build --no-cache
docker-compose up -d
```

### Slow Performance

```bash
# Enable GPU acceleration (if available)
# In .env:
EASYOCR_GPU=true

# Increase workers
MAX_WORKERS=8

# Check resource usage
docker stats
```

### Connection Issues

```bash
# Check if service is running
docker-compose ps

# Check port binding
netstat -tlnp | grep 8501

# Check firewall
sudo ufw status
sudo ufw allow 8501
```

## 📞 Support

- **Documentation**: Check [README.md](README.md) and [PRODUCTION_IMPROVEMENTS.md](PRODUCTION_IMPROVEMENTS.md)
- **Issues**: Review [PRODUCTION_READINESS_PLAN.md](PRODUCTION_READINESS_PLAN.md)
- **Logs**: `logs/streamlit_app.log`

## 🎯 Quick Commands Reference

```bash
# Development
streamlit run app_streamlit.py

# Testing
pytest tests/ -v
pytest tests/ --cov=. --cov-report=html

# Docker
docker-compose up -d           # Start
docker-compose down            # Stop
docker-compose logs -f         # View logs
docker-compose restart         # Restart

# Health Check
curl http://localhost:8501/_stcore/health

# Clean Up
docker-compose down -v         # Remove volumes
docker system prune -a         # Clean Docker
```

---

**For detailed production readiness information, see [PRODUCTION_IMPROVEMENTS.md](PRODUCTION_IMPROVEMENTS.md)**
