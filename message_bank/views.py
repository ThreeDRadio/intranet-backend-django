import os
import django_filters
from rest_framework import filters, viewsets
from rest_framework.decorators import action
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
        serializer = MessageSerializer(msg)
        return Response(serializer.data)


class MessageTypesViewSet(viewsets.ModelViewSet):
    permission_classes = [
        IsAuthenticatedOrWhitelist,
    ]
    queryset = MessageType.objects.all().order_by("type")
    serializer_class = MessageTypeSerializer
