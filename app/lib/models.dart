/// Data models mirroring the backend review API.
library;

class ReviewStatusInfo {
  final String reviewId;
  final String status;
  final double progress;
  final String detail;
  final String? error;

  ReviewStatusInfo({
    required this.reviewId,
    required this.status,
    required this.progress,
    required this.detail,
    this.error,
  });

  factory ReviewStatusInfo.fromJson(Map<String, dynamic> json) =>
      ReviewStatusInfo(
        reviewId: json['review_id'] as String,
        status: json['status'] as String,
        progress: (json['progress'] as num).toDouble(),
        detail: (json['detail'] as String?) ?? '',
        error: json['error'] as String?,
      );

  bool get isTerminal => status == 'completed' || status == 'failed';
}

class Finding {
  final String file;
  final int? line;
  final String severity;
  final String category;
  final String title;
  final String description;
  final String? suggestion;

  Finding({
    required this.file,
    this.line,
    required this.severity,
    required this.category,
    required this.title,
    required this.description,
    this.suggestion,
  });

  factory Finding.fromJson(Map<String, dynamic> json) => Finding(
        file: json['file'] as String,
        line: json['line'] as int?,
        severity: json['severity'] as String,
        category: json['category'] as String,
        title: json['title'] as String,
        description: json['description'] as String,
        suggestion: json['suggestion'] as String?,
      );
}

class ProjectScores {
  final int overall;
  final int architecture;
  final int security;
  final int performance;
  final int maintainability;
  final int testCoverageEstimate;
  final String technicalDebtEstimate;

  ProjectScores({
    required this.overall,
    required this.architecture,
    required this.security,
    required this.performance,
    required this.maintainability,
    required this.testCoverageEstimate,
    required this.technicalDebtEstimate,
  });

  factory ProjectScores.fromJson(Map<String, dynamic> json) => ProjectScores(
        overall: json['overall'] as int,
        architecture: json['architecture'] as int,
        security: json['security'] as int,
        performance: json['performance'] as int,
        maintainability: json['maintainability'] as int,
        testCoverageEstimate: json['test_coverage_estimate'] as int,
        technicalDebtEstimate: json['technical_debt_estimate'] as String,
      );
}

class ReviewReport {
  final ProjectScores scores;
  final String summary;
  final List<String> topCriticalIssues;
  final List<String> topImprovements;
  final List<String> highPriorityFiles;
  final List<String> mostComplexFiles;
  final List<String> securityRisks;
  final List<String> performanceBottlenecks;
  final List<String> architectureViolations;
  final String codeDuplicationSummary;
  final String estimatedRefactoringEffort;

  ReviewReport({
    required this.scores,
    required this.summary,
    required this.topCriticalIssues,
    required this.topImprovements,
    required this.highPriorityFiles,
    required this.mostComplexFiles,
    required this.securityRisks,
    required this.performanceBottlenecks,
    required this.architectureViolations,
    required this.codeDuplicationSummary,
    required this.estimatedRefactoringEffort,
  });

  static List<String> _strings(dynamic v) =>
      (v as List<dynamic>? ?? []).cast<String>();

  factory ReviewReport.fromJson(Map<String, dynamic> json) => ReviewReport(
        scores: ProjectScores.fromJson(json['scores'] as Map<String, dynamic>),
        summary: json['summary'] as String,
        topCriticalIssues: _strings(json['top_critical_issues']),
        topImprovements: _strings(json['top_improvements']),
        highPriorityFiles: _strings(json['high_priority_files']),
        mostComplexFiles: _strings(json['most_complex_files']),
        securityRisks: _strings(json['security_risks']),
        performanceBottlenecks: _strings(json['performance_bottlenecks']),
        architectureViolations: _strings(json['architecture_violations']),
        codeDuplicationSummary: json['code_duplication_summary'] as String,
        estimatedRefactoringEffort:
            json['estimated_refactoring_effort'] as String,
      );
}

class ReviewResult {
  final String reviewId;
  final String repositoryUrl;
  final String? branch;
  final String status;
  final String createdAt;
  final String? completedAt;
  final String? projectType;
  final Map<String, int> languages;
  final List<String> frameworks;
  final int filesReviewed;
  final bool rulesApplied;
  final List<Finding> findings;
  final ReviewReport? report;
  final String? error;

  ReviewResult({
    required this.reviewId,
    required this.repositoryUrl,
    this.branch,
    required this.status,
    required this.createdAt,
    this.completedAt,
    this.projectType,
    required this.languages,
    required this.frameworks,
    required this.filesReviewed,
    this.rulesApplied = false,
    required this.findings,
    this.report,
    this.error,
  });

  factory ReviewResult.fromJson(Map<String, dynamic> json) => ReviewResult(
        reviewId: json['review_id'] as String,
        repositoryUrl: json['repository_url'] as String,
        branch: json['branch'] as String?,
        status: json['status'] as String,
        createdAt: json['created_at'] as String,
        completedAt: json['completed_at'] as String?,
        projectType: json['project_type'] as String?,
        languages: (json['languages'] as Map<String, dynamic>? ?? {})
            .map((k, v) => MapEntry(k, v as int)),
        frameworks:
            (json['frameworks'] as List<dynamic>? ?? []).cast<String>(),
        filesReviewed: (json['files_reviewed'] as int?) ?? 0,
        rulesApplied: (json['rules_applied'] as bool?) ?? false,
        findings: (json['findings'] as List<dynamic>? ?? [])
            .map((f) => Finding.fromJson(f as Map<String, dynamic>))
            .toList(),
        report: json['report'] == null
            ? null
            : ReviewReport.fromJson(json['report'] as Map<String, dynamic>),
        error: json['error'] as String?,
      );
}

class ReviewHistoryItem {
  final String reviewId;
  final String repositoryUrl;
  final String? branch;
  final String status;
  final String createdAt;
  final String? completedAt;
  final int? overallScore;

  ReviewHistoryItem({
    required this.reviewId,
    required this.repositoryUrl,
    this.branch,
    required this.status,
    required this.createdAt,
    this.completedAt,
    this.overallScore,
  });

  factory ReviewHistoryItem.fromJson(Map<String, dynamic> json) =>
      ReviewHistoryItem(
        reviewId: json['review_id'] as String,
        repositoryUrl: json['repository_url'] as String,
        branch: json['branch'] as String?,
        status: json['status'] as String,
        createdAt: json['created_at'] as String,
        completedAt: json['completed_at'] as String?,
        overallScore: json['overall_score'] as int?,
      );
}
