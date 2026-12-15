import os
from django.http import HttpResponse
import django_filters
from django.conf import settings

from rest_framework import filters, viewsets
from rest_framework.decorators import action
from downloads.models import DownloadLink
from django.shortcuts import get_object_or_404
from message_bank.filters import MessagesFilter
from message_bank.models import Message, MessageType
from message_bank.serializers import MessageSerializer, MessageTypeSerializer
from session.permissions import IsAuthenticatedOrWhitelist
from rest_framework.response import Response


class MessagesViewSet(viewsets.ModelViewSet):
    permission_classes = [
        IsAuthenticatedOrWhitelist,
    ]
    queryset = Message.objects.all().order_by("-created")
    ordering_fields = (
        "created",
        "expirydate",
    )
    serializer_class = MessageSerializer
    filterset_class = MessagesFilter
    filter_backends = (
        filters.OrderingFilter,
        django_filters.rest_framework.DjangoFilterBackend,
    )

    @action(methods=["post"], detail=True)
    def audio(self, request, pk=None):
        msg = self.get_object()
        file = request.FILES["file"]
        directory = os.path.dirname(msg.path)
        if not os.path.exists(directory):
            os.makedirs(directory, 0o777)
        with open(os.path.join(directory, file.name), "wb") as destination:
            for chunk in file.chunks():
                destination.write(chunk)
        msg.filename = file.name
        msg.save()
        serializer = MessageSerializer(msg)
        return Response(serializer.data)

    @action(detail=True)
    def download(self, request, pk=None):
        msg = get_object_or_404(Message, pk=pk)
        path = (
            settings.MSG_BANK_BASE_PATH + "msg/" + msg.type.lower() + "/" + msg.filename
        )
        link = DownloadLink(name=msg.code, path=path)
        link.save()
        finalUrl = request.build_absolute_uri(
            settings.API_PREFIX + "download/" + str(link.id) + "/"
        )
        return HttpResponse('{"url":"' + finalUrl + '"}')


class MessageTypesViewSet(viewsets.ModelViewSet):
    permission_classes = [
        IsAuthenticatedOrWhitelist,
    ]
    queryset = MessageType.objects.all().order_by("type")
    serializer_class = MessageTypeSerializer
