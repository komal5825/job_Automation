from app.models.user import User
from app.models.profile import CandidateProfile, CandidateProfileVersion
from app.models.resume import Resume
from app.models.tailored import TailoredResume
from app.models.applications import Application, ApplicationEvent, ApplicationOutcome, AutomationTask, DesktopAgent
from app.models.jobs import DiscoveryRun, Job, JobMatch, JobPreferences, JobSource, UserJob

__all__ = ["User", "CandidateProfile", "CandidateProfileVersion", "Resume", "TailoredResume", "Application", "ApplicationEvent", "ApplicationOutcome", "AutomationTask", "DesktopAgent",
           "DiscoveryRun", "Job", "JobMatch", "JobPreferences", "JobSource", "UserJob"]
