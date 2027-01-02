"""What every route needs: the service container, the session cookie and the
request's network details."""

from __future__ import annotations

import ipaddress
from dataclasses import dataclass

from fastapi import Request, Response

from app.core.config import COOKIE_NAME, PLATFORM_COOKIE_NAME, Settings
from app.services.admin import (ModuleService, NumberingService, OrgService, RoleService, SettingsService,
                                SignatureService, SupportService, UserService)
from app.services.audit_files import AuditService, FileService
from app.services.auth import AuthService
from app.services.branding import BrandingService
from app.services.common import RequestMeta
from app.services.configuration import ConfigurationService, OrganisationService
from app.services.documents import DocumentService
from app.services.logbooks import LogbookService
from app.services.logbook_formats import LogbookFormatService
from app.services.risk import RiskService
from app.services.sop import SopService
from app.services.sop_register import SopRegisterService
from app.services.standard_forms import StandardFormService
from app.services.output import OutputService
from app.services.overview import OverviewService
from app.services.tasks import TaskService
from app.services.paper import PaperPageService
from app.services.personnel import PersonnelService
from app.services.quality import QualityService
from app.services.analysis import AnalysisService
from app.services.analytics import AnalyticsService
from app.services.engineering import EngineeringService
from app.services.data_trust import DataTrustService
from app.services.governance import GovernanceService
from app.services.intelligence import IntelligenceService
from app.services.reports import ReportService
from app.services.identification import IdentificationService
from app.services.scanning import ScanningService
from app.services.migration import MigrationService
from app.services.integrations import IntegrationService
from app.services.validation import ValidationService
from app.services.production import ProductionService
from app.services.quality_records import QualityRecordsService
from app.services.warehouse import WarehouseService
from app.services.training import TrainingService
from app.services.training_records import TrainingRecordsService
from app.services.platform import PlatformService
from app.services.platform_console import ConsoleService
from app.services.logbook_requests import LogbookRequestService
from app.services.sso import SsoService


@dataclass
class Services:
    settings: Settings
    auth: AuthService
    sso: SsoService
    platform: PlatformService
    console: ConsoleService
    logbook_requests: LogbookRequestService
    users: UserService
    roles: RoleService
    org: OrgService
    company_settings: SettingsService
    branding: BrandingService
    signatures: SignatureService
    modules: ModuleService
    numbering: NumberingService
    support: SupportService
    audit: AuditService
    files: FileService
    configuration: ConfigurationService
    organisation: OrganisationService
    documents: DocumentService
    logbooks: LogbookService
    logbook_formats: LogbookFormatService
    sop: SopService
    sop_register: SopRegisterService
    standard_forms: StandardFormService
    risk: RiskService
    training: TrainingService
    training_records: TrainingRecordsService
    personnel: PersonnelService
    paper: PaperPageService
    quality: QualityService
    quality_records: QualityRecordsService
    warehouse: WarehouseService
    production: ProductionService
    engineering: EngineeringService
    analytics: AnalyticsService
    intelligence: IntelligenceService
    analysis: AnalysisService
    data_trust: DataTrustService
    governance: GovernanceService
    reports: ReportService
    migration: MigrationService
    integrations: IntegrationService
    validation: ValidationService
    output: OutputService
    tasks: TaskService
    overview: OverviewService
    identification: IdentificationService
    scanning: ScanningService


def services(request: Request) -> Services:
    return request.app.state.services


def _address(host: str | None) -> str | None:
    """The caller's IP address, or nothing when a proxy passed on something else: that must not stop a sign-in."""
    try:
        return str(ipaddress.ip_address(host or ""))
    except ValueError:
        return None


def meta(request: Request) -> RequestMeta:
    return RequestMeta(ip=_address(request.client.host if request.client else None),
                       user_agent=request.headers.get("user-agent"))


def token(request: Request) -> str | None:
    return request.cookies.get(COOKIE_NAME)


def platform_token(request: Request) -> str | None:
    return request.cookies.get(PLATFORM_COOKIE_NAME)


def set_cookie(response: Response, settings: Settings, name: str, value: str) -> None:
    response.set_cookie(name, value, httponly=True, secure=settings.cookie_secure, samesite="strict",
                        max_age=settings.session_hours * 3600, path="/")


def clear_cookie(response: Response, settings: Settings, name: str) -> None:
    response.delete_cookie(name, path="/", secure=settings.cookie_secure, samesite="strict", httponly=True)
