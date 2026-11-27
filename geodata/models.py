from django.contrib.gis.db import models as geo_model
from django.db import models


class Province(models.Model):
    name = models.CharField(max_length=50)
    name_ne = models.CharField(max_length=100, null=True, blank=True)
    code = models.IntegerField(null=True, blank=True)
    cbs_code = models.IntegerField(null=True, blank=True)
    boundary = geo_model.GeometryField(srid=4326, blank=True, null=True)
    bbox = models.JSONField(null=True, blank=True)
    objects = models.Manager()

    class Meta:
        # Previously declared twice; the second definition silently replaced
        # the first, so `ordering` was never applied. Merged into one.
        ordering = ["name"]
        # Indexed on cbs_code alone, not (id, cbs_code): id is the primary key
        # and already uniquely indexed, and a composite led by it cannot serve a
        # lookup on the second column. The public API filters by cbs_code on its
        # own (?province=/?district=/?municipality= resolve to cbs_code), so that
        # was the one access path left unindexed.
        indexes = [models.Index(fields=["cbs_code"], name="province_cbs_code_idx")]

    def __str__(self):
        return str(self.name)


class District(models.Model):
    name = models.CharField(max_length=50)
    name_ne = models.CharField(max_length=100, null=True, blank=True)
    code = models.IntegerField(null=True, blank=True)
    cbs_code = models.IntegerField(null=True, blank=True)
    province = models.ForeignKey(
        "Province", related_name="district_provinces", on_delete=models.CASCADE
    )
    boundary = geo_model.GeometryField(srid=4326, blank=True, null=True)
    bbox = models.JSONField(null=True, blank=True)
    objects = models.Manager()

    def __str__(self):
        return str(self.name)

    class Meta:
        indexes = [models.Index(fields=["cbs_code"], name="district_cbs_code_idx")]


class Municipality(models.Model):
    name = models.CharField(max_length=50)
    name_ne = models.CharField(max_length=100, null=True, blank=True)
    province = models.ForeignKey(
        "Province",
        related_name="municipality_provinces",
        on_delete=models.CASCADE,
        blank=True,
        null=True,
    )
    district = models.ForeignKey(
        "District", related_name="municipality_districts", on_delete=models.CASCADE
    )
    code = models.IntegerField(null=True, blank=True)
    cbs_code = models.IntegerField(null=True, blank=True)
    boundary = geo_model.GeometryField(srid=4326, blank=True, null=True)
    bbox = models.JSONField(null=True, blank=True)
    objects = models.Manager()

    def __str__(self):
        return self.name

    class Meta:
        indexes = [models.Index(fields=["cbs_code"], name="municipality_cbs_idx")]


class Ward(models.Model):
    ward_number = models.IntegerField()
    municipality = models.ForeignKey(
        "Municipality", related_name="wards_municipality", on_delete=models.CASCADE
    )
    province_code = models.IntegerField(null=True, blank=True)
    district_code = models.IntegerField(null=True, blank=True)
    municipality_code = models.IntegerField(null=True, blank=True)
    boundary = geo_model.GeometryField(srid=4326, blank=True, null=True)
    bbox = models.JSONField(null=True, blank=True)
    objects = models.Manager()

    def __str__(self):
        return str(self.id) + "-->" + str(self.ward_number)

    class Meta:
        indexes = [models.Index(fields=["ward_number"], name="ward_number_idx")]
