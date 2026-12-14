# The official AWS Lambda base image for Python (CPU only).
FROM public.ecr.aws/lambda/python:3.12

# The libraries. opencv-python-headless replaces opencv-python, which needs
# screen libraries that a Lambda container does not have.
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt \
 && pip uninstall -y opencv-python \
 && pip install --no-cache-dir opencv-python-headless

# The reader and the Lambda entry point.
COPY ocr_vin.py handler.py ${LAMBDA_TASK_ROOT}/

# Load the models once while building, so that anything RapidOCR needs is
# already inside the image and nothing is downloaded when Lambda runs it.
RUN python -c "from rapidocr import RapidOCR; RapidOCR()"

CMD ["handler.handler"]
