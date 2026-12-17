import csv
import math
from datetime import date

from django.db import transaction, DatabaseError
from django.db.models import Count, Max
from django.http import HttpResponse
from django.shortcuts import get_object_or_404, render
from django_filters.rest_framework import DjangoFilterBackend
from drf_spectacular.utils import extend_schema
from rest_framework import filters, viewsets
from rest_framework.decorators import action
from rest_framework.response import Response

from session.permissions import IsAuthenticatedOrWhitelist

from .models import Playlist, PlaylistEntry, Show, Setting
from .serializers import (
    PlayCountSerializer,
    PlaylistEntrySerializer,
    PlaylistSerializer,
    ShowSerializer,
    ShowStatisticsQuerySerializer,
    ShowStatisticsSerializer,
    TopArtistSerializer,
)


# Create your views here.
def summary(request):
    startDate = request.GET.get("startDate", date.min)
    endDate = request.GET.get("endDate", date.max)
    reportFormat = request.GET.get("format")

    response = HttpResponse(content_type="text/csv")
    response["Content-Disposition"] = 'attachment; filename="play_summary.csv"'

    if reportFormat == "top20":
        playlists = Playlist.objects.filter(date__range=(startDate, endDate))
        out = csv.writer(response)
        out.writerow(
            [
                "show",
                "date",
                "start time",
                "artist",
                "track",
                "album",
                "local",
                "australian",
                "female",
                "new release",
            ]
        )

        for playlist in playlists:
            if playlist.show is None:
                showname = playlist.showname
                startTime = "0:00"
            else:
                showname = playlist.show.name
                startTime = playlist.show.startTime

            for track in playlist.tracks.all():
                out.writerow(
                    [
                        showname,
                        playlist.date,
                        startTime,
                        track.artist,
                        track.title,
                        track.album,
                        track.local,
                        track.australian,
                        track.female,
                        track.newRelease,
                    ]
                )

    else:
        out = csv.writer(response)
        out.writerow(
            [
                "Title of Work",
                "Composer/Arranger",
                "Artist",
                "Record Label",
                "Total No Usages Per Week",
                "Duration",
                "APRA use only",
            ]
        )

        songs = (
            PlaylistEntry.objects.filter(playlist__date__range=(startDate, endDate))
            .values("artist", "title", "duration")
            .annotate(plays=Count("duration"))
            .order_by("artist", "title", "-plays")
        )

        for song in songs:
            out.writerow(
                [
                    song["title"],
                    "",
                    song["artist"],
                    "",
                    song["plays"],
                    song["duration"],
                    "",
                ]
            )

    return response


def playlist(request, playlist_id):
    playlist = get_object_or_404(Playlist, pk=playlist_id)

    tracks = PlaylistEntry.objects.filter(playlist_id=playlist.pk).order_by(
        "index", "pk"
    )

    context = {
        "playlist": playlist,
        "tracks": tracks,
    }

    if request.method == "GET":
        if request.GET.get("format") == "text":
            if request.GET.get("album") == "true":
                context["printalbum"] = True
            response = render(request, "playlist/textview.html", context)
            response["Content-Type"] = "text/plain; charset=utf-8"
            return response

        if request.GET.get("format") == "song_artist":
            if request.GET.get("album") == "true":
                context["printalbum"] = True
            response = render(request, "playlist/songartistview.html", context)
            response["Content-Type"] = "text/plain; charset=utf-8"
            return response

        elif request.GET.get("format") == "csv":
            response = HttpResponse(content_type="text/csv")
            if playlist.show is None:
                response["Content-Disposition"] = (
                    'attachment; filename="'
                    + playlist.showname
                    + "-"
                    + playlist.date.isoformat()
                    + '.csv"'
                )
            else:
                response["Content-Disposition"] = (
                    'attachment; filename="'
                    + playlist.show.name
                    + "-"
                    + playlist.date.isoformat()
                    + '.csv"'
                )

            out = csv.writer(response)
            out.writerow(
                [
                    "artist",
                    "track",
                    "album",
                    "local",
                    "australian",
                    "female",
                    "new release",
                ]
            )

            for track in playlist.tracks.all().order_by("index"):
                out.writerow(
                    [
                        track.artist,
                        track.title,
                        track.album,
                        track.local,
                        track.australian,
                        track.female,
                        track.newRelease,
                    ]
                )
            return response


###############


class ShowViewSet(viewsets.ModelViewSet):
    queryset = Show.objects.all()
    serializer_class = ShowSerializer
    pagination_class = None
    permission_classes = [
        IsAuthenticatedOrWhitelist,
    ]
    filter_backends = (DjangoFilterBackend,)
    filter_fields = ("active",)

    @action(detail=True)
    def topartists(self, request, pk=None):
        show = self.get_object()
        top = (
            PlaylistEntry.objects.filter(playlist__show=show)
            .values("artist")
            .annotate(plays=Count("artist"))
            .order_by("-plays")[:10]
        )
        serializer = TopArtistSerializer(top, many=True)
        return Response(serializer.data)

    @extend_schema(
        parameters=[ShowStatisticsQuerySerializer],
        responses={200: ShowStatisticsSerializer(many=True)},
    )
    @action(detail=True)
    def statistics(self, request, pk=None):
        query_serializer = ShowStatisticsQuerySerializer(data=request.query_params)
        query_serializer.is_valid(raise_exception=True)
        targets = query_serializer.validated_data.get("targets")

        show = self.get_object()
        tracks = PlaylistEntry.objects.filter(playlist__show=show).count()
        local = (
            PlaylistEntry.objects.filter(playlist__show=show).filter(local=True).count()
        )
        australian = (
            PlaylistEntry.objects.filter(playlist__show=show)
            .filter(australian=True)
            .count()
        )
        female = (
            PlaylistEntry.objects.filter(playlist__show=show)
            .filter(female=True)
            .count()
        )
        newReleases = (
            PlaylistEntry.objects.filter(playlist__show=show)
            .filter(newRelease=True)
            .count()
        )
        artists = (
            PlaylistEntry.objects.filter(playlist__show=show).distinct("artist").count()
        )

        total = {"name": "Total tracks", "value": tracks}
        unique = {"name": "Unique artists", "value": artists}
        lq = {"name": "Local", "value": local}
        aq = {"name": "Australian", "value": australian}
        fq = {"name": "Female", "value": female}
        nrq = {"name": "New Releases", "value": newReleases}

        if targets:
            if show.customQuotas:
                lq["target"] = math.floor(tracks * (show.localQuota / 100.0))
                aq["target"] = math.floor(tracks * (show.australianQuota / 100.0))
                fq["target"] = math.floor(tracks * (show.femaleQuota / 100.0))
            if not show.customQuotas:
                defaultLocal = (
                    Setting.objects.filter(pk="local_quota")
                    .values_list("value", flat=True)
                    .first()
                )
                defaultLocalTarget = (
                    int(defaultLocal) if defaultLocal is not None else 0
                )
                defaultAus = (
                    Setting.objects.filter(pk="australian_quota")
                    .values_list("value", flat=True)
                    .first()
                )
                defaultAusTarget = int(defaultAus) if defaultAus is not None else 0
                defaultFem = (
                    Setting.objects.filter(pk="female_quota")
                    .values_list("value", flat=True)
                    .first()
                )
                defaultFemTarget = int(defaultFem) if defaultFem is not None else 0
                lq["target"] = math.floor(tracks * (defaultLocalTarget / 100.0))
                aq["target"] = math.floor(tracks * (defaultAusTarget / 100.0))
                fq["target"] = math.floor(tracks * (defaultFemTarget / 100.0))

        data = (total, unique, lq, aq, fq, nrq)

        serializer = ShowStatisticsSerializer(
            data, context={"request": request}, many=True
        )

        return Response(serializer.data)

    @action(detail=True)
    def playlists(self, request, pk=None):
        show = self.get_object()
        serializer = PlaylistSerializer(
            show.playlists.all().order_by("-date"),
            context={"request": request},
            many=True,
        )
        return Response(serializer.data)

    @action(detail=False)
    def active(self, request, pk=None):
        serializer = ShowSerializer(
            Show.objects.filter(active=True).order_by("id"),
            context={"request": request},
            many=True,
        )
        return Response(serializer.data)

    @action(detail=False, methods=["post"])
    def search(self, request, pk=None):
        if "ids" not in request.data:
            return Response({"error": "No search parameters provided."}, status=400)

        ids = request.data.get("ids")

        serializer = ShowSerializer(
            Show.objects.filter(id__in=ids).order_by("id"),
            context={"request": request},
            many=True,
        )
        return Response(serializer.data)


class PlaylistViewSet(viewsets.ModelViewSet):
    filter_backends = (filters.OrderingFilter,)
    queryset = Playlist.objects.all()
    serializer_class = PlaylistSerializer
    permission_classes = [
        IsAuthenticatedOrWhitelist,
    ]
    ordering_fields = ("date",)

    @action(
        detail=True,
    )
    def tracks(self, request, pk=None):
        post = self.get_object()
        serializer = PlaylistEntrySerializer(
            post.tracks.all().order_by("index", "pk"),
            context={"request": request},
            many=True,
        )
        return Response(serializer.data)


class PlaylistEntryViewSet(viewsets.ModelViewSet):
    queryset = PlaylistEntry.objects.all()
    serializer_class = PlaylistEntrySerializer
    permission_classes = [
        IsAuthenticatedOrWhitelist,
    ]

    @action(
        detail=False,
    )
    def today(self, request):
        queryset = (
            PlaylistEntry.objects.filter(playlist__date=date.today())
            .values("artist", "title", "album")
            .annotate(plays=Count("title"))
            .order_by("artist", "-plays")
        )
        page = self.paginate_queryset(queryset)
        if page is not None:
            serializer = PlayCountSerializer(
                page, context={"request": request}, many=True
            )
            return self.get_paginated_response(serializer.data)
        serializer = PlayCountSerializer(queryset, many=True)
        return Response(serializer.data)

    @action(detail=True, methods=["post"])
    def move(self, request, pk=None):
        if "to" not in request.data:
            return Response({"error": "No move to index provided."}, status=400)

        to_idx = request.data.get("to")

        # "to" can be present but null (or another non-integer JSON value);
        # comparing those against ints raises TypeError instead of a 400.
        if not isinstance(to_idx, int) or isinstance(to_idx, bool) or to_idx <= 0:
            return Response({"error": "Invalid move to index."}, status=400)

        # Next, get all entries for this playlist and check the latest index.
        # Send back a bad request if the user tries to move this one outside
        # of the 1 -> largest idx range.
        # PlaylistEntry.index is nullable: entries without an index must not
        # count towards the largest index. The old order_by("index").last()
        # could return an unindexed entry on Postgres (NULLS LAST), making
        # largest_idx None and crashing the comparison below (issue #92).
        largest_idx = PlaylistEntry.objects.filter(
            playlist=self.get_object().playlist, index__isnull=False
        ).aggregate(Max("index"))["index__max"]

        if largest_idx is None or to_idx > largest_idx:
            return Response({"error": "Invalid move to index."}, status=400)

        subject = self.get_object()
        from_idx = subject.index

        if from_idx is None:
            return Response(
                {"error": "Cannot move an entry without an index."}, status=400
            )

        if from_idx == to_idx:  # Nice try
            return Response({}, status=204)

        lower_idx = min(from_idx, to_idx)
        upper_idx = max(from_idx, to_idx)
        entry_range = PlaylistEntry.objects.filter(playlist=subject.playlist).filter(
            index__gte=lower_idx, index__lte=upper_idx
        )
        direction = -1 if from_idx < to_idx else 1

        try:
            with transaction.atomic():
                for entry in entry_range:
                    if entry.id == subject.id:
                        continue

                    entry.index = entry.index + direction
                    entry.save()
                # Finish by updating the subject of this move.
                subject.index = to_idx
                subject.save()
        except DatabaseError:
            return Response(
                {"error": "Failed to update records. No move to was done."}, status=500
            )

        # No content, so reply with a 204.
        return Response({}, status=204)
