# Образ для МКР: Jupyter + PySpark 3.5 (Linux, Java 17) + клієнт Kafka.
FROM quay.io/jupyter/pyspark-notebook:spark-3.5.0
RUN pip install --no-cache-dir kafka-python-ng==2.2.3 seaborn
ENV PYSPARK_SUBMIT_ARGS="--packages org.apache.spark:spark-sql-kafka-0-10_2.12:3.5.0 pyspark-shell"
ENV PYTHONPATH=/usr/local/spark/python:/usr/local/spark/python/lib/py4j-0.10.9.7-src.zip
RUN mkdir -p /home/jovyan/.ivy2
WORKDIR /home/jovyan/work
