"""The FastAPI application."""

from __future__ import annotations

import logging

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse

from app.api import ext
from app.api.deps import Services
from app.api.v1 import (admin, sso, analytics, auth, codes, company, console, documents, engineering, governance, intelligence, logbook_formats, logbook_requests, output, overview, paper, personnel, platform, production, quality, reports, risk, sop, sop_register, migration, integrations, validation,
                        quality_records, training, training_records, warehouse)
from app.core.config import CLIENT_HEADER, Settings
from app.db.base import TxFactory
from app.core.request_path import REQUEST_PATH
from app.domain.errors import DomainError
from app.security.tokens import SecretBox
from app.services.admin import (ModuleService, NumberingService, OrgService, RoleService, SettingsService,
                                SignatureService, SupportService, UserService)
from app.services.audit_files import AuditService, FileService, make_storage
from app.services.auth import AuthService
from app.services.branding import BrandingService
from app.services.configuration import ConfigurationService, OrganisationService
from app.services.documents import DocumentService
from app.services.logbooks import LogbookService
from app.services.logbook_formats import LogbookFormatService
from app.services.output import OutputService
from app.services.overview import OverviewService
from app.services.risk import RiskService
from app.services.sop import SopService
from app.services.sop_register import SopRegisterService
from app.services.standard_forms import StandardFormService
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

log = logging.getLogger("ardva")

UNSAFE = {"POST", "PUT", "PATCH", "DELETE"}

SECURITY_HEADERS = {
    "X-Content-Type-Options": "nosniff",
    "X-Frame-Options": "DENY",
    "Referrer-Policy": "no-referrer",
    "Cross-Origin-Opener-Policy": "same-origin",
    "Permissions-Policy": "camera=(self), microphone=(), geolocation=()",
    "Content-Security-Policy": "default-src 'none'; frame-ancestors 'none'",
    "Cache-Control": "no-store",
}


def build_services(settings: Settings, app_tx: TxFactory, platform_tx: TxFactory,
                   reporting_tx: TxFactory | None = None) -> Services:
    box = SecretBox(settings.secret_box_key)
    auth_service = AuthService(app_tx, box, settings, reporting_tx)
    signatures = SignatureService()
    users = UserService()
    docs = DocumentService(auth_service, signatures)
    training_service = TrainingService(auth_service, signatures)
    docs.on_effective.append(training_service.on_version_effective)
    users.on_role_added.append(training_service.sync_user)
    personnel_service = PersonnelService(auth_service, signatures)
    training_service.on_completed.append(personnel_service.schedule_check)
    training_records = TrainingRecordsService(auth_service, signatures)
    training_records.training = training_service
    training_records.on_completed.append(personnel_service.schedule_check)
    quality_service = QualityService(auth_service, signatures)
    records_service = QualityRecordsService(auth_service, signatures)
    warehouse_service = WarehouseService(auth_service, signatures)
    production_service = ProductionService(auth_service, signatures)
    engineering_service = EngineeringService(auth_service, signatures)
    governance_service = GovernanceService(auth_service, signatures)
    validation_service = ValidationService(auth_service, signatures)
    analytics_service = AnalyticsService(auth_service, signatures)
    files = FileService(make_storage(settings), settings.max_upload_bytes)
    configuration = ConfigurationService(auth_service, signatures)
    formats = LogbookFormatService(auth_service, signatures, files)
    sop_service = SopService(auth_service, signatures, docs)
    sop_register_service = SopRegisterService(auth_service, signatures, records_service)
    risk_service = RiskService(auth_service, signatures)
    platform_service = PlatformService(platform_tx, box)
    logbooks = LogbookService(auth_service, signatures)
    requests_service = LogbookRequestService(logbooks, files)
    identification = IdentificationService(files, settings.public_url)
    return Services(
        identification=identification, scanning=ScanningService(identification, warehouse_service, auth_service),
        settings=settings, auth=auth_service, sso=SsoService(app_tx, box, settings, auth_service),
        platform=platform_service, console=ConsoleService(platform_service, files, box, settings.issuer), logbook_requests=requests_service, users=users,
        roles=RoleService(), org=OrgService(), company_settings=SettingsService(), branding=BrandingService(files), signatures=signatures,
        modules=ModuleService(auth_service, signatures), numbering=NumberingService(), support=SupportService(),
        audit=AuditService(), files=files, configuration=configuration, organisation=OrganisationService(), paper=PaperPageService(auth_service, signatures, files),
        documents=docs, logbooks=logbooks, logbook_formats=formats, sop=sop_service, sop_register=sop_register_service,
        standard_forms=StandardFormService(files), risk=risk_service, training=training_service, training_records=training_records,
        personnel=personnel_service,
        output=OutputService(files), overview=OverviewService(), tasks=TaskService(quality_service, records_service, [warehouse_service, production_service, engineering_service, governance_service, validation_service, training_records, formats, sop_service, sop_register_service, risk_service, requests_service]),
        quality=quality_service,
        quality_records=records_service, warehouse=warehouse_service, production=production_service,
        engineering=engineering_service, analytics=analytics_service,
        intelligence=IntelligenceService(auth_service, signatures, analytics_service), analysis=AnalysisService(analytics_service),
        data_trust=DataTrustService(analytics_service),
        governance=governance_service, reports=ReportService(auth_service, signatures, analytics_service),
        migration=MigrationService(auth_service, signatures), integrations=IntegrationService(box), validation=validation_service,
    )


def create_app(settings: Settings | None = None, app_tx: TxFactory | None = None,
               platform_tx: TxFactory | None = None, reporting_tx: TxFactory | None = None) -> FastAPI:
    settings = settings or Settings()
    settings.check()
    if app_tx is None or platform_tx is None:
        from app.db.sqlalchemy_db import SqlAlchemyTxFactory
        app_tx = app_tx or SqlAlchemyTxFactory(settings.database_url)
        platform_tx = platform_tx or SqlAlchemyTxFactory(settings.platform_database_url, pool_size=2)
        if reporting_tx is None and settings.reporting_database_url:
            reporting_tx = SqlAlchemyTxFactory(settings.reporting_database_url, pool_size=4)

    app = FastAPI(title="Ardva Solutions API", version="1.0.0-p1",
                  docs_url="/api/docs" if settings.environment == "development" else None,
                  openapi_url="/api/openapi.json" if settings.environment == "development" else None)
    app.state.services = build_services(settings, app_tx, platform_tx, reporting_tx)

    @app.middleware("http")
    async def guard(request: Request, call_next):
        REQUEST_PATH.set(f"{request.method} {request.url.path}"[:300])
        # State-changing requests must come from the web client: a custom header
        # cannot be sent cross-site without a CORS pre-flight, which is refused.
        if request.method in UNSAFE and request.headers.get(CLIENT_HEADER) != "web":
            return JSONResponse({"error": {"code": "client_header_missing",
                                           "message": "Requests must come from the Ardva Solutions web app."}},
                                status_code=403)
        response = await call_next(request)
        for name, value in SECURITY_HEADERS.items():
            response.headers.setdefault(name, value)
        if settings.cookie_secure:
            response.headers.setdefault("Strict-Transport-Security", "max-age=31536000; includeSubDomains")
        return response

    @app.exception_handler(DomainError)
    async def domain_error(_request: Request, exc: DomainError):
        return JSONResponse({"error": {"code": exc.code, "message": exc.message, "details": exc.details}},
                            status_code=exc.status)

    @app.exception_handler(RequestValidationError)
    async def validation_error(_request: Request, exc: RequestValidationError):
        fields = [{"field": ".".join(str(p) for p in e["loc"][1:]), "message": e["msg"]} for e in exc.errors()]
        return JSONResponse({"error": {"code": "invalid", "message": "Check the highlighted fields.",
                                       "details": {"fields": fields}}}, status_code=422)

    @app.get("/health", include_in_schema=False)
    def health():
        return {"status": "ok"}

    app.include_router(auth.router)
    app.include_router(sso.router)
    app.include_router(admin.router)
    app.include_router(company.router)
    app.include_router(documents.router)
    app.include_router(training.router)
    app.include_router(training_records.router)
    app.include_router(personnel.router)
    app.include_router(logbook_formats.router)
    app.include_router(paper.router)
    app.include_router(quality.router)
    app.include_router(quality_records.router)
    app.include_router(sop.router)
    app.include_router(sop_register.router)
    app.include_router(risk.router)
    app.include_router(warehouse.router)
    app.include_router(production.router)
    app.include_router(engineering.router)
    app.include_router(analytics.router)
    app.include_router(intelligence.router)
    app.include_router(governance.router)
    app.include_router(reports.router)
    app.include_router(migration.router)
    app.include_router(integrations.router)
    app.include_router(validation.router)
    app.include_router(ext.router)
    app.include_router(output.router)
    app.include_router(overview.router)
    app.include_router(logbook_requests.router)
    app.include_router(codes.router)
    app.include_router(codes.public)
    app.include_router(platform.router)
    app.include_router(console.router)
    return app
