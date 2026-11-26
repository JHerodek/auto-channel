# Imagem do Lambda de render (F6-T03a). FFmpeg do ffmpeg.lock (ADR-015), só ffmpeg e ffprobe.
# Sem credencial AWS, sem banco: a função só usa as URLs pré-assinadas do evento.

FROM public.ecr.aws/lambda/python:3.12 AS fetch
RUN dnf install -y xz tar gzip && dnf clean all
COPY ffmpeg.lock /tmp/ffmpeg.lock
COPY scripts/fetch-ffmpeg /tmp/fetch-ffmpeg
RUN python /tmp/fetch-ffmpeg --lock /tmp/ffmpeg.lock --dest /tmp/ff --platform linux-x64 \
 && mkdir -p /opt/ffmpeg && cp /tmp/ff/bin/ffmpeg /tmp/ff/bin/ffprobe /opt/ffmpeg/

FROM public.ecr.aws/lambda/python:3.12
COPY --from=fetch /opt/ffmpeg /opt/ffmpeg
COPY backend/src/autochannel/render/fonts/ /opt/fonts/
COPY infra/lambda-render/contract.py infra/lambda-render/handler.py infra/lambda-render/validate.py ${LAMBDA_TASK_ROOT}/
COPY backend/src/autochannel/render/ffmpeg/argcheck.py ${LAMBDA_TASK_ROOT}/
ENV FFMPEG_PATH=/opt/ffmpeg/ffmpeg FFPROBE_PATH=/opt/ffmpeg/ffprobe FONTS_DIR=/opt/fonts
CMD ["handler.handler"]
