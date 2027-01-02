"""Database models for PediaPro.

Phase 1 establishes the foundation models (users, settings, activity log).
Later phases add the clinical and financial domain models. Importing them
here ensures SQLAlchemy registers every table when ``db.create_all()`` runs.
"""
from app.models.about_person import AboutPerson
from app.models.activity_log import ActivityLog
from app.models.user_session import UserSession
from app.models.loyalty import LoyaltyRedemption
from app.models.ai_usage import AiUsage
from app.models.appointment import (
    ACTIVE_STATUSES,
    APPOINTMENT_STATUSES,
    APPOINTMENT_TYPES,
    DEFAULT_APPT_TYPE,
    STATUS_TRANSITIONS,
    VISIT_TYPE_COLORS,
    Appointment,
    VisitType,
    type_minutes,
)
from app.models.doctor_schedule import WEEKDAY_ORDER, DoctorSchedule
from app.models.schedule_exception import ScheduleException
from app.models.waitlist import WAITLIST_STATUSES, WaitlistEntry
from app.models.booking_request import (REQUEST_SOURCES, REQUEST_STATUSES,
                                        BookingRequest)
from app.models.online_payment import OnlinePayment
from app.models.crm import (IDENTITY_KINDS, LEAD_STAGES, LOST_REASONS,
                            SOURCE_KINDS, Contact, ContactIdentity, Lead,
                            LeadEvent)
from app.models.clinic_room import ClinicRoom, RoomAssignment
from app.models.nursing_station import NursingStation
from app.models.vaccine_plan import VaccinePlanItem
from app.models.vaccine_course import VaccineCourse
from app.models.dental import (ALL_TEETH, CONDITIONS, PRIMARY_TEETH,
                               PERMANENT_TEETH, SURFACES, ToothFinding)
from app.models.dental_plan import (ITEM_STATUSES, PLAN_STATUSES,
                                    TreatmentPlan, TreatmentPlanItem)
from app.models.reminder_action import ReminderAction
from app.models.lookup import Lookup
from app.models.family import Family
from app.models.diagnosis import DIAGNOSIS_TYPES, ICD_VERSIONS, Diagnosis
from app.models.growth_record import GrowthRecord
from app.models.measurement import Measurement
from app.models.panel_template import PanelTemplate
from app.models.visit_template import VisitTemplate
from app.models.medical_certificate import CERT_KINDS, MedicalCertificate
from app.models.place import (BED_KINDS, SPACE_KINDS, UNIT_KINDS,
                             Bed, Space, Unit)
from app.models.admission import OUTCOMES, Admission, BedStay
from app.models.closure import Closure
from app.models.patient_need import PatientNeed
from app.models.retention import RecordDestruction, RetentionRule
from app.models.round_note import ROUND_TRENDS, RoundNote
from app.models.medication import (DOSE_OUTCOMES, ROUTES, MedicationDose,
                                  MedicationOrder)
from app.models.bed_charge import BedCharge
from app.models.settlement import (SETTLEMENT_BASES,
                                  SETTLEMENT_STATUSES, Settlement)
from app.models.duty import (DUTY_COVER, DUTY_PAYABLE, DUTY_ROLE_ICONS,
                            DUTY_ROLES, DUTY_STATUSES,
                            Duty, DutyRate, DutyRole, DutySlot)
from app.models.panel_alert_rule import PanelAlertRule
from app.models.chart_review import ChartReview
from app.models.discharge_summary import DischargeSummary
from app.models.record_review import (RecordReview, RecordReviewFinding,
                                     RecordReviewItem, RecordReviewMember)
from app.models.surgical_count import (SurgicalCount,
                                      SurgicalCountItem)
from app.models.operative_report import OperativeReport
from app.models.postop_plan import LEVELS as POSTOP_LEVELS, PostOpPlan
from app.models.specimen import Specimen
from app.models.preop_assessment import PreOpAssessment, PreOpRisk
from app.models.implant import (ImplantDevice, ImplantEvent, ImplantRecall,
                                ImplantRecallContact)
from app.models.recovery_equipment import (RecoveryCheck, RecoveryCheckLine,
                                           RecoveryItem)
from app.models.support_access import SupportAction, SupportWindow
from app.models.risk_assessment import RISK_KINDS, RiskAssessment
from app.models.care_plan import (GOAL_PROGRESS, CarePlan,
                                  CarePlanGoal)
from app.models.patient_education import (METHODS, PatientEducation,
                                          REQUIRED_TOPICS, TOPICS)
from app.models.emergency_visit import (ARRIVALS, DISPOSITIONS,
                                        EmergencyVisit)
from app.models.emergency_order import EmergencyOrder
from app.models.restraint import KINDS as RESTRAINT_KINDS, Restraint
from app.models.sedation import (DISPOSITIONS as SEDATION_DISPOSITIONS,
                                 KINDS as SEDATION_KINDS,
                                 SedationRecord, required_for)
from app.models.resuscitation import (ALS_MINUTES, OUTCOMES as RESUS_OUTCOMES,
                                        Resuscitation)
from app.models.verbal_order import (CHANNELS as VERBAL_CHANNELS,
                                     VerbalOrder)
from app.models.refusal import (ELEMENTS as REFUSAL_ELEMENTS,
                                KINDS as REFUSAL_KINDS, Refusal)
from app.models.line import (HIGH_RISK as LINE_HIGH_RISK,
                             KINDS as LINE_KINDS, OFFERED as LINE_OFFERED,
                             RISKY as LINE_RISKY, Line)
from app.models.opinion import (KINDS as OPINION_KINDS, Opinion,
                                URGENCIES as OPINION_URGENCIES,
                                required_for as opinion_items)
from app.models.nutrition import (DIET_DOMAIN, DietOrder,
                                  NutritionAssessment)
from app.models.abbreviation import (Abbreviation,
                                     CONTEXTS as ABBREV_CONTEXTS,
                                     KINDS as ABBREV_KINDS)
from app.models.referral import (ExternalDoctor, Referral,
                                 DOCTOR as DOCTOR_REFERRAL_KIND,
                                 KINDS as REFERRAL_KINDS,
                                 REFERRAL as REFERRAL_KIND,
                                 TRANSFER as TRANSFER_KIND)
from app.models.responsibility import CareResponsibility
from app.models.handover import Handover, HandoverItem
from app.models.deterioration import DeteriorationCall
from app.models.pain import (ELEMENTS as PAIN_ELEMENTS, PainAssessment,
                             PainScreen, TOOL_DOMAIN as PAIN_TOOL_DOMAIN)
from app.models.nursing import (ABCDE as NURSING_ABCDE,
                                KINDS as NURSING_KINDS, NursingAssessment)
from app.models.blood import (BloodRequest, PRODUCTS,
                              REQUEST_STATES, Transfusion,
                              URGENCIES)
from app.models.dose_prep import DosePrep
from app.models.high_alert import HighAlertDrug
from app.models.lasa_pair import LasaPair
from app.models.med_error import (ERROR_OUTCOMES, ERROR_STAGES,
                                  OUTCOME_BANDS, MedicationError)
from app.models.theatre import (ANAESTHESIA_TYPES, AnaesthesiaPlan,
                               CASE_TYPE_ICONS, CASE_TYPES, CHECK_ITEMS,
                               CHECK_STOPS, CaseType, DoctorCaseRate,
                               OPERATION_STATUSES,
                               Operation, PreOpReview, REVIEW_KINDS,
                               PREOP_KINDS, SITE_SIDES,
                               REVIEW_VERDICTS, SafetyCheck, Theatre)
from app.models.observation import (AVPU, INTERVALS, OXYGEN_SUPPORT,
                                   Observation, ObservationOrder,
                                   due_at, lateness_grace)
from app.models.parent import (
    CLIENT_CATEGORIES,
    PARENT_RELATIONS,
    ClientCategory,
    Parent,
)
from app.models.history_import import ImportBatch, ImportedService
from app.models.privilege import (MAX_REVIEW_YEARS, PRIVILEGE_KINDS,
                                  ClinicalPrivilege)
from app.models.patient import (
    BLOOD_TYPES,
    CONSENT_TYPES,
    GENDERS,
    PROBLEM_STATUSES,
    Consent,
    Patient,
    PanelHistory,
    PatientProblem,
)
from app.models.apgar import APGAR_MINUTES, APGAR_SIGNS, ApgarScore
from app.models.cardio_rules import (DECISION_STATUSES, RULE_STATUSES,
                                      CardioFollowupDecision, CardioRuleSet)
from app.models.tpn import STAGES as TPN_STAGES, TpnOrder
from app.models.metabolic import (
    PLAN_SEVERITIES,
    SCREEN_STATUSES,
    EmergencyPlan,
    NewbornScreen,
)
from app.models.patient_flag import FLAG_LEVELS, PatientFlag
from app.models.patient_medication import PatientMedication
from app.models.medication_review import (MedicationReview,
                                          REVIEW_DECISIONS)
from app.models.med_reconciliation import MedReconciliation
from app.models.micro import (CultureIsolate, CultureResult,
                              CultureSusceptibility, IpcAlert, MicroAntibiotic,
                              MicroOrganism)
from app.models.cleaning import CleaningArea, CleaningDone, CleaningTask
from app.models.sterilization import (HldTest, SterilizationReview, Sterilizer,
                                      SterilizerCycle)
from app.models.ipc_outbreak import (DiseaseReport, Outbreak, OutbreakCase,
                                     OutbreakStep)
from app.models.ipc_program import (BundleCheck, BundleElement, CareBundle,
                                    HaiCase, IpcDecision, IpcMeeting)
from app.models.patient_merge import PatientMerge
from app.models.breast_milk import MilkBag
from app.models.controlled import ControlledEntry, ControlledItem
from app.models.own_medicine import OwnMedicine
from app.models.adverse_reaction import AdverseReaction
from app.models.drug_recall import DrugRecall
from app.models.stewardship import RestrictedAntimicrobial, StewardshipReview
from app.models.emergency_cart import CartCheck, CartItem, CartUse
from app.models.dtc import DrugShortage, DtcAnnualReview, DtcDecision, DtcMeeting
from app.models.med_family import (FirstDoseObservation, FirstDoseWatch, MedCounselling,
                                  SelfAdministration)
from app.models.staff_certificate import StaffCertificate
from app.models.staff_file import (StaffCredential, StaffEducation, StaffEvaluation, StaffJob,
                                   StaffOrientation)
from app.models.palliative import PalliativePlan, PalliativeReview
from app.models.tranquilization import RapidTranquilization
from app.models.care_program import ProgramEnrollment, ProgramSession, ViralMarker
from app.models.needs_screen import NeedsScreen
from app.models.medical_assessment import HistoryReview, MedicalAssessment
from app.models.mdt import MdtMeeting
from app.models.stay_leave import StayLeave
from app.models.stay_transport import StayTransport
from app.models.family_question import FamilyQuestion
from app.models.belonging import Belonging, LostItem
from app.models.guideline import ClinicalGuideline, GuidelineEvent
from app.models.ambulance import AmbulanceCall, AmbulanceReadiness, AmbulanceVehicle
from app.models.telemedicine import TeleEncounter, TeleReview
from app.models.imaging_quality import ImagingQc, ImagingQcReview, ServiceReview
from app.models.blood_bank import BloodSupplier, BloodUnit
from app.models.quality import (ImprovementProject, MeasureValue, PerformanceMeasure,
                                ProactiveAssessment, QualityDecision, QualityMeeting,
                                QualitySelfEvaluation, RiskItem, RiskReport)
from app.models.user_capability import UserCapability
from app.models.permissions import MODULES, ROLE_PERMISSIONS, ROLES
from app.models.role import Role
from app.models.saved_report import SavedReport
from app.models.setting import Setting
from app.models.user import User
from app.models.visit import (
    INVESTIGATION_STATUSES,
    VISIT_STATUSES,
    PatientAttachment,
    Visit,
    VisitInvestigation,
    VisitMedication,
    VisitService,
)
from app.models.drugbook import (
    DOSE_BASES,
    PREGNANCY_CATEGORIES,
    DrugClass,
    GenericDoseBand,
    GenericDrug,
)
from app.models.vital_signs import VitalSigns
from app.models.vaccine import (
    SETTLEMENT_REASONS,
    PatientVaccine,
    VACCINE_EVENT_TYPES,
    VACCINE_ROUTES,
    VACCINE_TYPES,
    Vaccine,
    VaccineBrand,
    VaccineCredit,
    VaccineBrandDose,
    VaccineScheduleDose,
    VaccineScheduleTemplate,
    VaccineSettlement,
)
from app.models.inventory import (
    LOW_STOCK_QTY,
    NEAR_EXPIRY_DAYS,
    RECEIPT_REASONS,
    Supplier,
    VaccineAdjustment,
    VaccineInventory,
)
from app.models.service import (CARE_BASES, CareCharge,
                               INVOICE_SECTIONS, INVOICE_SECTION_ICONS,
                               InvoiceSection, 
    COMMISSION_TYPES,
    ETA_ITEM_TYPES,
    SERVICE_CATEGORIES,
    SERVICE_TYPE_ICONS,
    SERVICE_TYPES,
    DoctorServiceCommission,
    Service,
    ServiceBundleItem,
    ServiceConsumable,
    ServiceType,
    service_type_for_category,
)
from app.models.package import (
    PackageUse,
    PatientPackage,
    ServicePackage,
)
from app.models.invoice import (
    INVOICE_KINDS,
    INVOICE_STATUSES,
    PAYMENT_METHODS,
    REFERENCE_METHODS,
    CashDrawerDay,
    CashierShift,
    Invoice,
    InvoiceItem,
    Payment,
    RefundRequest,
    DiscountRequest,
)
from app.models.service_change import ServiceChange
from app.models.pharmacy_intervention import PharmacyIntervention
from app.models.custom_form import CustomForm, FormEntry
from app.models.phone_call import PhoneCall
from app.models.data_quality import DqDaily
from app.models.order_pattern import OrderPattern, SuggestionFeedback
from app.models.vaccine_pattern import VaccinePattern
from app.models.form_key import FormKey
from app.models.payer import (
    CLAIM_STATUSES,
    COVERAGE_TYPES,
    PAYER_TYPES,
    Claim,
    ClaimItem,
    ClaimLine,
    CLAIM_DECISIONS,
    PatientCoverage,
    PayerContract,
    PayerType,
    PayerContractRate,
    PayerContractGroup,
    PayerContractRule,
    PayerContractTerm,
    InsuranceApproval,
    PayerEntity,
    PayerServiceRate,
)
from app.models.einvoice import EINVOICE_STATUSES, EInvoiceDocument
from app.models.cash_account import ACCOUNT_KINDS, CashAccount
from app.models.cash_count import COUNT_STATUSES, CashCount
from app.models.cash_movement import CASH_MOVEMENT_KINDS, CashMovement
from app.models.bank_line import BANK_LINE_STATUSES, BankLine
from app.models.expense import EXPENSE_CATEGORIES, Expense
from app.models.prescription import (
    DRUG_FORMS,
    INVESTIGATION_KINDS,
    NOT_A_SAMPLE,
    RX_PAGE_SIZES,
    Drug,
    DrugInteraction,
    Investigation,
    Prescription,
    PrescriptionInvestigation,
    PrescriptionItem,
    RxPreset,
    RxPresetItem,
    RxPrintTemplate,
)
from app.models.message import (
    AUTOMATION_TYPES,
    DEFAULT_BIRTHDAY_BODY,
    MESSAGE_DIRECTIONS,
    DELIVERY_RANK,
    MESSAGE_STATUSES,
    OCCASION_TYPES,
    SEND_MODES,
    SKIP_REASONS,
    SYSTEM_TEMPLATE_TYPES,
    TEMPLATE_DEFAULTS,
    TEMPLATE_VARIABLES,
    DEFAULT_QUICK_REPLIES,
    Conversation,
    MessageLog,
    MessageTemplate,
    QuickReply,
)
from app.models.feedback import FEEDBACK_STATUSES, Feedback
from app.models.site_item import SITE_KINDS, SiteItem
from app.models.complaint import Complaint, ComplaintEvent
from app.models.survey_question import SurveyQuestion
from app.models.store import (
    DOC_KINDS,
    DOC_PREFIXES,
    MOVEMENT_KINDS,
    WAREHOUSE_KINDS,
    StockMovement,
    StoreDocument,
    StoreItem,
    Warehouse,
)
from app.models.purchase import PO_STATUSES, PurchaseOrder, PurchaseOrderItem
from app.models.payable import (
    SUPPLIER_PAYMENT_METHODS,
    SupplierInstallment,
    SupplierPayment,
)
from app.models.doctor_payout import DOCTOR_PAYOUT_METHODS, DoctorPayout
from app.models.refund_notice import REFUND_SCOPES, RefundNotice
from app.models.patient_credit import CREDIT_KINDS, CREDIT_METHOD, PatientCredit
from app.models.discount import (DISCOUNT_TYPES, VACCINE_SCOPE,
                                 DiscountMember, NamedDiscount)
from app.models.cost_centre import CostCentre
from app.models.lab_reference import (RANGE_KINDS, RANGE_SEXES, LabAnalyte,
                                       LabConsumable, LabRange,
                                       LabResultValue, LabTestAnalyte,
                                       ReagentLot, ReferralLab,
                                       ReferralInvoice, ReferralLabPrice,
                                       SampleRejection, SpecimenStore,
                                       LabReflexRule, LabReflexHit)
from app.models.unit_staff import BreakGlass, UnitStaff
from app.models.sample_transfer import SampleBatch, SampleBatchItem
from app.models.result_share import ResultShare
from app.models.assessment import (Assessment, AssessmentForm, AssessmentShare,
                                   QuestionnaireRequest, QuestionnaireText)
from app.models.severity import SeverityRecord, SeverityScore, SeverityUnitChoice
from app.models.equipment import (Equipment, EquipmentEvent,
                                  EquipmentTraining)
from app.models.radiation_safety import (ApronCheck, AreaMeasurement,
                                         DoseBadgeReading, MriScreening,
                                         RadiationWorker, StaffBloodCount)
from app.models.facility_safety import (FireDrill, FireSystemCheck,
                                        FireTraining, UtilityCheck,
                                        UtilitySystem)
from app.models.safety_program import (ConstructionCheck, ConstructionProject,
                                       HazardousMaterial, PestControlVisit,
                                       RestrictedArea, RoundFinding, SafetyRound,
                                       VisitorPass, WasteHandover)
from app.models.preparedness import (CallTreeEntry, EmergencyHazard,
                                     ExternalInspection, HospitalPlan)
from app.models.governance import (CommitteeCharter, CommitteeReview,
                                   ContractedService, ContractEvaluation,
                                   EthicsIssue, GovernanceReport,
                                   SupplierEvaluation)
from app.models.staff_health import OccupationalRisk, StaffHealthEntry
from app.models.teaching import (ResearchExport, ResearchParticipant, ResearchProtocol,
                                 ResearchSafetyEvent, TeachingConcern, Trainee,
                                 TraineeAssessment, TrainingRotation)
from app.models.community import (Advertisement, CommunityActivity,
                                  CommunityPartner, NeedsAssessment)
from app.models.incident import Incident
from app.models.rca import RcaCause, RcaProblem  # noqa: E402,F401
from app.models.payer_form import PayerForm  # noqa: E402,F401
from app.models.hand_hygiene import (HandHygieneAction,
                                     HandHygieneFacilityCheck,
                                     HandHygieneOpportunity,
                                     HandHygieneSession, HandHygieneTraining)
from app.models.med_storage import (OutageDecision, PowerOutage,
                                    StorageArea, StorageInspection,
                                    TempReading)
from app.models.lab_quality import (METHOD_CHECK_KINDS, EqaRound,
                                    LabCompetency,
                                    LabProcedure, MethodCheck, PoctDevice,
                                    PoctOperator, PoctQc, QcMaterial,
                                    QcReview, QcRun)
from app.models.accounting import (
    ACCOUNT_TYPES,
    PERIOD_STATUSES,
    Account,
    AccountingPeriod,
    JournalEntry,
    JournalLine,
    JournalRevision,
)
from app.models.device import (
    CONNECTION_TYPES,
    DEVICE_TYPES,
    IMPORT_MODES,
    DeviceMeasurement,
    DeviceStudy,
    DeviceStudyValue,
    MedicalDevice,
)

# DOCTOR_EASE د-٥ — fluid balance on the ward.
from app.models.fluid_balance import FluidEntry
# DOCTOR_EASE ع-٢ — the breathing machine's settings.
from app.models.ventilation import VentSetting
# DOCTOR_EASE ح-٢ — apnoea, bradycardia and desaturation episodes.
from app.models.neonatal_event import NeonatalEvent
# DOCTOR_EASE ح-٣ — phototherapy sessions.
from app.models.phototherapy import PhotoSession
from app.models.kangaroo import CARERS as KMC_CARERS, KangarooSession
# LAB_GLAB360_PLAN م-٢ أ — the analysers and their result files.
from app.models.lab_device import LabDevice, LabDeviceCode, LabImportLine, LabImportRun
from app.models.interop import FhirReceiver, FhirShare
# SPECIALTY_REVIEW «جراحة الأطفال» — the child's own operations.
from app.models.surgery_history import PatientSurgery
from app.models.parent_page import ParentPage
from app.models.parent_page_stat import ParentPageStat
from app.models.parent_link_ask import ParentLinkAsk
from app.models.parent_request import ParentRequest
from app.models.parent_reading import ParentReading
from app.models.parent_card import CARD_TEXT_STATUSES, ParentCardText
from app.models.parent_question import QUESTION_STATUSES, ParentQuestion
from app.models.sugar_report import SugarReport
from app.models.two_factor import BackupCode, UserSecurity
from app.models.record_trail import TRAIL_ACTIONS, RecordTrail

__all__ = [
    "KMC_CARERS", "KangarooSession",
    "APGAR_MINUTES", "APGAR_SIGNS", "TpnOrder", "TPN_STAGES", "ApgarScore",
    "RULE_STATUSES", "CardioRuleSet", "DECISION_STATUSES", "CardioFollowupDecision",
    "FluidEntry",
    "VentSetting",
    "NeonatalEvent",
    "PhotoSession",
    "LabDevice",
    "LabDeviceCode",
    "LabImportRun",
    "LabImportLine",
    "User",
    "Setting",
    "SavedReport",
    "AboutPerson",
    "ActivityLog",
    "UserSession",
    "LoyaltyRedemption",
    "AiUsage",
    "Family",
    "ClinicRoom",
    "Lookup",
    "RoomAssignment",
    "NursingStation",
    "VaccinePlanItem",
    "VaccineCourse",
    "ReminderAction",
    "Parent",
    "Patient",
    "ClinicalPrivilege",
    "PRIVILEGE_KINDS",
    "MAX_REVIEW_YEARS",
    "PanelHistory",
    "NewbornScreen",
    "EmergencyPlan",
    "SCREEN_STATUSES",
    "PLAN_SEVERITIES",
    "Observation",
    "Unit",
    "Space",
    "Bed",
    "UNIT_KINDS",
    "SPACE_KINDS",
    "BED_KINDS",
    "Admission",
    "RoundNote",
    "MedicationOrder",
    "MedicationDose",
    "BedCharge",
    "Settlement",
    "SETTLEMENT_STATUSES",
    "SETTLEMENT_BASES",
    "Duty",
    "DutySlot",
    "DutyRate",
    "DUTY_STATUSES",
    "DUTY_PAYABLE",
    "DUTY_COVER",
    "DUTY_ROLES",
    "DUTY_ROLE_ICONS",
    "DutyRole",
    "PanelAlertRule",
    "ChartReview",
    "DischargeSummary",
    "RecordReview",
    "RecordReviewFinding",
    "RecordReviewItem",
    "RecordReviewMember",
    "SurgicalCount",
    "SurgicalCountItem",
    "OperativeReport",
    "PostOpPlan", "POSTOP_LEVELS",
    "Specimen", "PreOpAssessment", "PreOpRisk",
    "ImplantDevice", "ImplantEvent", "ImplantRecall", "ImplantRecallContact",
    "RecoveryItem", "RecoveryCheck", "RecoveryCheckLine",
    "SupportWindow", "SupportAction",
    "RiskAssessment",
    "RISK_KINDS",
    "CarePlan",
    "CarePlanGoal",
    "GOAL_PROGRESS",
    "PatientEducation",
    "EmergencyVisit",
    "EmergencyOrder",
    "Restraint",
    "RESTRAINT_KINDS",
    "SedationRecord",
    "SEDATION_KINDS",
    "SEDATION_DISPOSITIONS",
    "required_for",
    "Resuscitation",
    "RESUS_OUTCOMES",
    "ALS_MINUTES",
    "VerbalOrder",
    "VERBAL_CHANNELS",
    "Refusal",
    "REFUSAL_KINDS",
    "REFUSAL_ELEMENTS",
    "Line",
    "LINE_KINDS",
    "LINE_HIGH_RISK",
    "LINE_OFFERED",
    "LINE_RISKY",
    "Abbreviation",
    "ABBREV_KINDS",
    "ABBREV_CONTEXTS",
    "Referral",
    "ExternalDoctor",
    "DOCTOR_REFERRAL_KIND",
    "REFERRAL_KINDS",
    "REFERRAL_KIND",
    "TRANSFER_KIND",
    "CareResponsibility",
    "Handover",
    "HandoverItem",
    "DeteriorationCall",
    "PainScreen",
    "PainAssessment",
    "PAIN_ELEMENTS",
    "PAIN_TOOL_DOMAIN",
    "NursingAssessment",
    "NURSING_KINDS",
    "NURSING_ABCDE",
    "DietOrder",
    "NutritionAssessment",
    "DIET_DOMAIN",
    "Opinion",
    "OPINION_KINDS",
    "OPINION_URGENCIES",
    "opinion_items",
    "ARRIVALS",
    "DISPOSITIONS",
    "TOPICS",
    "REQUIRED_TOPICS",
    "METHODS",
    "BloodRequest",
    "Transfusion",
    "PRODUCTS",
    "URGENCIES",
    "REQUEST_STATES",
    "DosePrep",
    "HighAlertDrug",
    "LasaPair",
    "MedicationError",
    "ERROR_STAGES",
    "ERROR_OUTCOMES",
    "OUTCOME_BANDS",
    "Theatre",
    "Operation",
    "CASE_TYPES",
    "CASE_TYPE_ICONS",
    "CaseType",
    "ANAESTHESIA_TYPES",
    "AnaesthesiaPlan",
    "PREOP_KINDS",
    "SITE_SIDES",
    "DoctorCaseRate",
    "PreOpReview",
    "REVIEW_KINDS",
    "REVIEW_VERDICTS",
    "SafetyCheck",
    "DOSE_OUTCOMES",
    "ROUND_TRENDS",
    "BedStay", "Closure", "PatientNeed",
    "RecordDestruction", "RetentionRule",
    "OUTCOMES",
    "ObservationOrder",
    "INTERVALS",
    "OXYGEN_SUPPORT",
    "AVPU",
    "due_at",
    "lateness_grace",
    "PatientProblem",
    "PROBLEM_STATUSES",
    "Consent",
    "CONSENT_TYPES",
    "Appointment",
    "VisitType",
    "VISIT_TYPE_COLORS",
    "DoctorSchedule",
    "Visit",
    "VisitInvestigation",
    "VisitService",
    "PatientAttachment",
    "INVESTIGATION_STATUSES",
    "VitalSigns",
    "Diagnosis",
    "GrowthRecord",
    "Measurement",
    "PanelTemplate",
    "VisitTemplate",
    "MedicalCertificate",
    "CERT_KINDS",
    "ROLES",
    "Role",
    "FLAG_LEVELS",
    "MODULES",
    "PatientFlag",
    "PatientMedication",
    "MedicationReview",
    "MedReconciliation",
    "MicroOrganism",
    "IpcAlert",
    "PatientMerge",
    "MilkBag",
    "ControlledItem",
    "ControlledEntry",
    "OwnMedicine",
    "AdverseReaction",
    "DrugRecall",
    "RestrictedAntimicrobial",
    "StewardshipReview",
    "CartItem",
    "CartCheck",
    "CartUse",
    "DtcMeeting",
    "DtcDecision",
    "DtcAnnualReview",
    "DrugShortage",
    "MedCounselling",
    "SelfAdministration",
    "FirstDoseWatch",
    "FirstDoseObservation",
    "StaffCertificate",
    "StaffCredential",
    "StaffJob",
    "StaffOrientation",
    "StaffEducation",
    "StaffEvaluation",
    "PalliativePlan",
    "PalliativeReview",
    "RapidTranquilization",
    "ProgramEnrollment",
    "NeedsScreen",
    "MedicalAssessment",
    "HistoryReview",
    "MdtMeeting",
    "StayLeave",
    "StayTransport",
    "FamilyQuestion",
    "Belonging",
    "LostItem",
    "ClinicalGuideline",
    "GuidelineEvent",
    "AmbulanceCall",
    "AmbulanceReadiness",
    "AmbulanceVehicle",
    "TeleEncounter",
    "TeleReview",
    "ImagingQc",
    "ImagingQcReview",
    "ServiceReview",
    "BloodSupplier",
    "BloodUnit",
    "ProgramSession",
    "ViralMarker",
    "PerformanceMeasure",
    "MeasureValue",
    "RiskItem",
    "ProactiveAssessment",
    "RiskReport",
    "ImprovementProject",
    "QualityMeeting",
    "QualityDecision",
    "QualitySelfEvaluation",
    "CleaningArea", "CleaningDone", "CleaningTask",
    "HldTest", "SterilizationReview", "Sterilizer", "SterilizerCycle",
    "DiseaseReport", "Outbreak", "OutbreakCase", "OutbreakStep",
    "BundleCheck", "BundleElement", "CareBundle", "HaiCase", "IpcDecision", "IpcMeeting",
    "MicroAntibiotic",
    "CultureResult",
    "CultureIsolate",
    "CultureSusceptibility",
    "REVIEW_DECISIONS",
    "UserCapability",
    "ROLE_PERMISSIONS",
    "PARENT_RELATIONS",
    "CLIENT_CATEGORIES",
    "ClientCategory",
    "ImportBatch",
    "ImportedService",
    "GENDERS",
    "BLOOD_TYPES",
    "APPOINTMENT_STATUSES",
    "APPOINTMENT_TYPES",
    "DEFAULT_APPT_TYPE",
    "type_minutes",
    "ACTIVE_STATUSES",
    "STATUS_TRANSITIONS",
    "ScheduleException",
    "WaitlistEntry",
    "BookingRequest",
    "CostCentre",
    "UnitStaff",
    "BreakGlass",
    "OnlinePayment",
    "REQUEST_STATUSES",
    "REQUEST_SOURCES",
    "WAITLIST_STATUSES",
    "WEEKDAY_ORDER",
    "VISIT_STATUSES",
    "DIAGNOSIS_TYPES",
    "ICD_VERSIONS",
    "Vaccine",
    "VisitMedication",
    "AccountingPeriod",
    "PERIOD_STATUSES",
    "DrugClass",
    "GenericDrug",
    "GenericDoseBand",
    "DOSE_BASES",
    "PREGNANCY_CATEGORIES",
    "VaccineBrand",
    "VaccineCredit",
    "ToothFinding",
    "TreatmentPlan",
    "TreatmentPlanItem",
    "PLAN_STATUSES",
    "ITEM_STATUSES",
    "ALL_TEETH",
    "PRIMARY_TEETH",
    "PERMANENT_TEETH",
    "CONDITIONS",
    "SURFACES",
    "VaccineSettlement",
    "SETTLEMENT_REASONS",
    "VaccineBrandDose",
    "VaccineScheduleTemplate",
    "VaccineScheduleDose",
    "PatientVaccine",
    "VACCINE_ROUTES",
    "VACCINE_TYPES",
    "VACCINE_EVENT_TYPES",
    "Supplier",
    "VaccineAdjustment",
    "VaccineInventory",
    "NEAR_EXPIRY_DAYS",
    "LOW_STOCK_QTY",
    "RECEIPT_REASONS",
    "Service",
    "ServiceBundleItem",
    "ServiceConsumable",
    "INVOICE_SECTIONS",
    "INVOICE_SECTION_ICONS",
    "InvoiceSection",
    "CARE_BASES",
    "CareCharge",
    "ServiceType",
    "ServicePackage",
    "INVOICE_KINDS",
    "PatientPackage",
    "PackageUse",
    "DoctorServiceCommission",
    "SERVICE_CATEGORIES",
    "SERVICE_TYPES",
    "SERVICE_TYPE_ICONS",
    "service_type_for_category",
    "COMMISSION_TYPES",
    "ETA_ITEM_TYPES",
    "Invoice",
    "InvoiceItem",
    "Payment",
    "CashDrawerDay",
    "CashierShift",
    "CashAccount",
    "ACCOUNT_KINDS",
    "CashMovement",
    "CASH_MOVEMENT_KINDS",
    "CashCount",
    "BankLine",
    "BANK_LINE_STATUSES",
    "COUNT_STATUSES",
    "INVOICE_STATUSES",
    "PAYMENT_METHODS",
    "REFERENCE_METHODS",
    "PayerEntity",
    "Claim",
    "ClaimItem",
    "ClaimLine",
    "CLAIM_DECISIONS",
    "CLAIM_STATUSES",
    "PayerServiceRate",
    "PayerContract",
    "PayerType",
    "PayerContractRate",
    "FormKey",
    "PayerContractGroup",
    "PayerContractRule",
    "PayerContractTerm",
    "InsuranceApproval",
    "PatientCredit",
    "CREDIT_KINDS",
    "CREDIT_METHOD",
    "PatientCoverage",
    "PAYER_TYPES",
    "COVERAGE_TYPES",
    "EInvoiceDocument",
    "EINVOICE_STATUSES",
    "Expense",
    "EXPENSE_CATEGORIES",
    "Drug",
    "DrugInteraction",
    "Investigation",
    "Prescription",
    "PrescriptionItem",
    "PrescriptionInvestigation",
    "RxPreset",
    "RxPresetItem",
    "RxPrintTemplate",
    "DRUG_FORMS",
    "INVESTIGATION_KINDS",
    "NOT_A_SAMPLE",
    "RX_PAGE_SIZES",
    "Conversation",
    "DEFAULT_QUICK_REPLIES",
    "MessageLog",
    "MessageTemplate",
    "QuickReply",
    "DELIVERY_RANK",
    "MESSAGE_STATUSES",
    "MESSAGE_DIRECTIONS",
    "OCCASION_TYPES",
    "SEND_MODES",
    "SKIP_REASONS",
    "AUTOMATION_TYPES",
    "SYSTEM_TEMPLATE_TYPES",
    "TEMPLATE_DEFAULTS",
    "TEMPLATE_VARIABLES",
    "DEFAULT_BIRTHDAY_BODY",
    "StoreItem",
    "StockMovement",
    "StoreDocument",
    "Warehouse",
    "DOC_KINDS",
    "DOC_PREFIXES",
    "WAREHOUSE_KINDS",
    "MOVEMENT_KINDS",
    "PurchaseOrder",
    "PurchaseOrderItem",
    "SupplierPayment",
    "DOCTOR_PAYOUT_METHODS",
    "DoctorPayout",
    "REFUND_SCOPES",
    "RefundNotice",
    "SupplierInstallment",
    "SUPPLIER_PAYMENT_METHODS",
    "PO_STATUSES",
    "NamedDiscount",
    "DiscountMember",
    "DISCOUNT_TYPES",
    "VACCINE_SCOPE",
    "Feedback",
    "SITE_KINDS",
    "SiteItem",
    "FEEDBACK_STATUSES",
    "Complaint",
    "ComplaintEvent",
    "SurveyQuestion",
    "MedicalDevice",
    "DeviceMeasurement",
    "DeviceStudy",
    "DeviceStudyValue",
    "DEVICE_TYPES",
    "CONNECTION_TYPES",
    "IMPORT_MODES",
    "RefundRequest",
    "DiscountRequest",
    "ServiceChange",
    "PharmacyIntervention",
    "CustomForm",
    "FormEntry",
    "PhoneCall",
    "DqDaily",
    "OrderPattern",
    "SuggestionFeedback",
    "VaccinePattern",
    "Account",
    "JournalEntry",
    "JournalLine",
    "JournalRevision",
    "ACCOUNT_TYPES",
    "LabAnalyte",
    "LabConsumable",
    "LabTestAnalyte",
    "LabReflexRule",
    "LabReflexHit",
    "LabRange",
    "LabResultValue",
    "SampleRejection",
    "SampleBatch",
    "SampleBatchItem",
    "ResultShare",
    "Assessment",
    "SeverityRecord",
    "SeverityScore",
    "SeverityUnitChoice",
    "AssessmentForm",
    "AssessmentShare",
    "QuestionnaireRequest",
    "QuestionnaireText",
    "SpecimenStore",
    "ReferralLabPrice",
    "ReferralInvoice",
    "ReferralLab",
    "ReagentLot",
    "QcMaterial",
    "QcRun",
    "QcReview",
    "EqaRound",
    "PoctDevice",
    "PoctOperator",
    "Equipment",
    "EquipmentEvent",
    "EquipmentTraining",
    "ApronCheck",
    "AreaMeasurement",
    "DoseBadgeReading",
    "MriScreening",
    "RadiationWorker",
    "StaffBloodCount",
    "FireDrill",
    "SafetyRound",
    "RestrictedArea",
    "VisitorPass",
    "RoundFinding",
    "HazardousMaterial",
    "WasteHandover",
    "PestControlVisit",
    "ConstructionProject",
    "ConstructionCheck",
    "EmergencyHazard",
    "CallTreeEntry",
    "HospitalPlan",
    "ExternalInspection",
    "CommitteeCharter",
    "CommitteeReview",
    "GovernanceReport",
    "EthicsIssue",
    "ContractedService",
    "ContractEvaluation",
    "SupplierEvaluation",
    "OccupationalRisk",
    "StaffHealthEntry",
    "Trainee",
    "TrainingRotation",
    "TraineeAssessment",
    "TeachingConcern",
    "ResearchProtocol",
    "ResearchExport",
    "ResearchParticipant",
    "ResearchSafetyEvent",
    "CommunityPartner",
    "NeedsAssessment",
    "CommunityActivity",
    "Advertisement",
    "FireSystemCheck",
    "FireTraining",
    "UtilityCheck",
    "UtilitySystem",
    "Incident",
    "HandHygieneAction",
    "HandHygieneFacilityCheck",
    "HandHygieneOpportunity",
    "HandHygieneSession",
    "HandHygieneTraining",
    "LabCompetency",
    "StorageArea",
    "StorageInspection",
    "TempReading",
    "PowerOutage",
    "OutageDecision",
    "PoctQc",
    "LabProcedure",
    "MethodCheck",
    "METHOD_CHECK_KINDS",
    "RANGE_KINDS",
    "RANGE_SEXES",
    "Contact",
    "ContactIdentity",
    "Lead",
    "LeadEvent",
    "IDENTITY_KINDS",
    "LEAD_STAGES",
    "LOST_REASONS",
    "SOURCE_KINDS",
    "FhirReceiver",
    "FhirShare",
    "PatientSurgery",
    "ParentPage",
    "ParentPageStat",
    "ParentLinkAsk",
    "ParentRequest", "ParentReading", "CARD_TEXT_STATUSES", "ParentCardText",
    "QUESTION_STATUSES", "ParentQuestion", "SugarReport",
    "BackupCode",
    "UserSecurity",
    "TRAIL_ACTIONS", "RecordTrail",
]
from app.models.appointment_hold import HOLD_STATES, AppointmentHold
from app.models.doctor_note import NOTE_STATES, DoctorNote
