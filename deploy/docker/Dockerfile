FROM docker.io/python:3.12.12-slim-bookworm

WORKDIR /code

ENV PYTHONDONTWRITEBYTECODE=1
ENV PYTHONUNBUFFERED=1

RUN apt-get update && apt-get install -y \
    curl \
    gdal-bin \
    libgdal-dev \
    libproj-dev \
    libgeos-dev \
    gcc \
    python3-dev \
    postgresql-client \
    && rm -rf /var/lib/apt/lists/*

ENV CPLUS_INCLUDE_PATH=/usr/include/gdal
ENV C_INCLUDE_PATH=/usr/include/gdal

RUN pip install --upgrade pip
COPY ./deploy/dependencies/requirements.txt requirements.txt
RUN pip install --no-cache-dir setuptools==80.9.0
RUN pip install -r requirements.txt

COPY . /code

RUN chmod +x /code/entrypoint.sh

ENTRYPOINT ["/code/entrypoint.sh"]
CMD ["/usr/local/bin/uwsgi", "--ini", "uwsgi/uwsgi.prod.ini"]
