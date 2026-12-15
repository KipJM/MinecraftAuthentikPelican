FROM python:3.15
LABEL authors="Kip"

ADD main.py .

RUN pip install authentik-client requests

CMD ["python", "./main.py"]