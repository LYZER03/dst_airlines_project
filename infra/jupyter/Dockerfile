FROM jupyter/minimal-notebook:latest

USER root
COPY requirements/base.txt requirements/model.txt /opt/dst/requirements/
RUN python -m pip install --no-cache-dir -r /opt/dst/requirements/model.txt matplotlib seaborn
COPY ml /opt/dst/ml
COPY shared /opt/dst/shared
ENV PYTHONPATH=/opt/dst

USER jovyan
CMD ["sh", "-ec", ": \"${JUPYTER_TOKEN:?Set JUPYTER_TOKEN in .env}\"; exec start-notebook.sh"]
