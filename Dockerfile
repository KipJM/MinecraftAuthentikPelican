FROM python:3.15-alpine
LABEL authors="Kip"

ADD main.py .

RUN pip install authentik-client requests

CMD ["python", "-u", "main.py"]