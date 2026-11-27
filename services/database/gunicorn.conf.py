# Gunicorn settings shared by all three services (each service keeps its own copy
# so every image can be built from its own directory).
import os

bind = f"0.0.0.0:{os.getenv('PORT', '8080')}"
workers = int(os.getenv("GUNICORN_WORKERS", "2"))
threads = int(os.getenv("GUNICORN_THREADS", "4"))
worker_class = "gthread"
timeout = int(os.getenv("GUNICORN_TIMEOUT", "30"))
graceful_timeout = 20
keepalive = 5
# /dev/shm is writable even when the container's root filesystem is read-only.
worker_tmp_dir = "/dev/shm" if os.path.isdir("/dev/shm") else None
accesslog = "-"
errorlog = "-"
loglevel = os.getenv("LOG_LEVEL", "info")
# Include the mesh request id so one request can be followed across services.
access_log_format = '%(h)s "%(r)s" %(s)s %(b)s %(M)sms req_id=%({x-request-id}i)s'
