import 'package:flutter/material.dart';

import '../api_client.dart';
import '../models.dart';

class ResultScreen extends StatefulWidget {
  final ApiClient api;
  final String reviewId;
  const ResultScreen({super.key, required this.api, required this.reviewId});

  @override
  State<ResultScreen> createState() => _ResultScreenState();
}

class _ResultScreenState extends State<ResultScreen> {
  ReviewResult? _result;
  String? _error;

  @override
  void initState() {
    super.initState();
    _load();
  }

  Future<void> _load() async {
    try {
      final result = await widget.api.getResult(widget.reviewId);
      if (mounted) setState(() => _result = result);
    } catch (e) {
      if (mounted) setState(() => _error = e.toString());
    }
  }

  @override
  Widget build(BuildContext context) {
    final result = _result;
    if (_error != null) {
      return Scaffold(
        appBar: AppBar(title: const Text('Review')),
        body: Center(child: Text('Failed to load: $_error')),
      );
    }
    if (result == null) {
      return Scaffold(
        appBar: AppBar(title: const Text('Review')),
        body: const Center(child: CircularProgressIndicator()),
      );
    }
    return DefaultTabController(
      length: 2,
      child: Scaffold(
        appBar: AppBar(
          title: Text(
            result.repositoryUrl.replaceFirst(RegExp(r'^https?://'), ''),
            style: const TextStyle(fontSize: 16),
          ),
          bottom: const TabBar(tabs: [
            Tab(icon: Icon(Icons.dashboard), text: 'Dashboard'),
            Tab(icon: Icon(Icons.bug_report), text: 'Issues'),
          ]),
        ),
        body: TabBarView(children: [
          _DashboardTab(result: result),
          _IssuesTab(findings: result.findings),
        ]),
      ),
    );
  }
}

// ---------------------------------------------------------------------------
// Dashboard
// ---------------------------------------------------------------------------

class _DashboardTab extends StatelessWidget {
  final ReviewResult result;
  const _DashboardTab({required this.result});

  @override
  Widget build(BuildContext context) {
    final report = result.report;
    if (result.status == 'failed') {
      return Center(
        child: Padding(
          padding: const EdgeInsets.all(24),
          child: Text('Review failed:\n${result.error ?? "unknown error"}',
              textAlign: TextAlign.center),
        ),
      );
    }
    if (report == null) {
      return const Center(child: Text('No report available'));
    }
    return ListView(
      padding: const EdgeInsets.all(16),
      children: [
        _scoresGrid(context, report.scores),
        const SizedBox(height: 16),
        _infoCard(context, 'Project', [
          'Type: ${result.projectType ?? "unknown"}',
          'Frameworks: ${result.frameworks.join(", ")}',
          'Languages: ${result.languages.keys.take(6).join(", ")}',
          'Files reviewed: ${result.filesReviewed}',
          'Custom rules: ${result.rulesApplied ? "applied" : "none (generic review)"}',
          'Technical debt: ${report.scores.technicalDebtEstimate}',
          'Refactoring effort: ${report.estimatedRefactoringEffort}',
        ]),
        _sectionCard(context, 'Summary', [report.summary]),
        _sectionCard(context, 'Top Critical Issues', report.topCriticalIssues),
        _sectionCard(context, 'Top Improvements', report.topImprovements),
        _sectionCard(context, 'Security Risks', report.securityRisks),
        _sectionCard(
            context, 'Performance Bottlenecks', report.performanceBottlenecks),
        _sectionCard(
            context, 'Architecture Violations', report.architectureViolations),
        _sectionCard(context, 'High Priority Files', report.highPriorityFiles),
        _sectionCard(context, 'Most Complex Files', report.mostComplexFiles),
        _sectionCard(
            context, 'Code Duplication', [report.codeDuplicationSummary]),
      ],
    );
  }

  Widget _scoresGrid(BuildContext context, ProjectScores scores) {
    final entries = <(String, int)>[
      ('Overall', scores.overall),
      ('Architecture', scores.architecture),
      ('Security', scores.security),
      ('Performance', scores.performance),
      ('Maintainability', scores.maintainability),
      ('Test Coverage', scores.testCoverageEstimate),
    ];
    return Wrap(
      spacing: 12,
      runSpacing: 12,
      children: entries.map((e) => _ScoreTile(label: e.$1, score: e.$2)).toList(),
    );
  }

  Widget _infoCard(BuildContext context, String title, List<String> lines) {
    return Card(
      child: Padding(
        padding: const EdgeInsets.all(16),
        child: Column(
          crossAxisAlignment: CrossAxisAlignment.start,
          children: [
            Text(title, style: Theme.of(context).textTheme.titleMedium),
            const SizedBox(height: 8),
            ...lines.map((l) => Padding(
                  padding: const EdgeInsets.only(bottom: 2),
                  child: Text(l),
                )),
          ],
        ),
      ),
    );
  }

  Widget _sectionCard(BuildContext context, String title, List<String> items) {
    if (items.isEmpty) return const SizedBox.shrink();
    return Card(
      margin: const EdgeInsets.only(top: 12),
      child: Padding(
        padding: const EdgeInsets.all(16),
        child: Column(
          crossAxisAlignment: CrossAxisAlignment.start,
          children: [
            Text(title, style: Theme.of(context).textTheme.titleMedium),
            const SizedBox(height: 8),
            ...items.map((item) => Padding(
                  padding: const EdgeInsets.only(bottom: 6),
                  child: Row(
                    crossAxisAlignment: CrossAxisAlignment.start,
                    children: [
                      const Text('•  '),
                      Expanded(child: Text(item)),
                    ],
                  ),
                )),
          ],
        ),
      ),
    );
  }
}

class _ScoreTile extends StatelessWidget {
  final String label;
  final int score;
  const _ScoreTile({required this.label, required this.score});

  Color get _color {
    if (score >= 80) return Colors.green;
    if (score >= 60) return Colors.orange;
    return Colors.red;
  }

  @override
  Widget build(BuildContext context) {
    return SizedBox(
      width: 108,
      child: Card(
        child: Padding(
          padding: const EdgeInsets.symmetric(vertical: 14),
          child: Column(
            children: [
              SizedBox(
                width: 56,
                height: 56,
                child: Stack(
                  fit: StackFit.expand,
                  children: [
                    CircularProgressIndicator(
                      value: score / 100,
                      color: _color,
                      backgroundColor: _color.withValues(alpha: 0.15),
                      strokeWidth: 5,
                    ),
                    Center(
                        child: Text('$score',
                            style:
                                const TextStyle(fontWeight: FontWeight.bold))),
                  ],
                ),
              ),
              const SizedBox(height: 8),
              Text(label,
                  style: Theme.of(context).textTheme.bodySmall,
                  textAlign: TextAlign.center),
            ],
          ),
        ),
      ),
    );
  }
}

// ---------------------------------------------------------------------------
// Issue explorer
// ---------------------------------------------------------------------------

class _IssuesTab extends StatefulWidget {
  final List<Finding> findings;
  const _IssuesTab({required this.findings});

  @override
  State<_IssuesTab> createState() => _IssuesTabState();
}

class _IssuesTabState extends State<_IssuesTab> {
  static const _severityOrder = ['critical', 'high', 'medium', 'low', 'info'];

  String _query = '';
  String? _severity;
  String? _category;

  List<Finding> get _filtered {
    var items = widget.findings.where((f) {
      if (_severity != null && f.severity != _severity) return false;
      if (_category != null && f.category != _category) return false;
      if (_query.isNotEmpty) {
        final q = _query.toLowerCase();
        return f.title.toLowerCase().contains(q) ||
            f.description.toLowerCase().contains(q) ||
            f.file.toLowerCase().contains(q);
      }
      return true;
    }).toList();
    items.sort((a, b) => _severityOrder
        .indexOf(a.severity)
        .compareTo(_severityOrder.indexOf(b.severity)));
    return items;
  }

  @override
  Widget build(BuildContext context) {
    final categories =
        widget.findings.map((f) => f.category).toSet().toList()..sort();
    final filtered = _filtered;

    return Column(
      children: [
        Padding(
          padding: const EdgeInsets.fromLTRB(16, 12, 16, 4),
          child: TextField(
            decoration: const InputDecoration(
              hintText: 'Search issues, files…',
              prefixIcon: Icon(Icons.search),
              border: OutlineInputBorder(),
              isDense: true,
            ),
            onChanged: (v) => setState(() => _query = v),
          ),
        ),
        SizedBox(
          height: 48,
          child: ListView(
            scrollDirection: Axis.horizontal,
            padding: const EdgeInsets.symmetric(horizontal: 16),
            children: [
              for (final sev in _severityOrder)
                Padding(
                  padding: const EdgeInsets.only(right: 8, top: 6, bottom: 6),
                  child: FilterChip(
                    label: Text(sev),
                    selected: _severity == sev,
                    onSelected: (sel) =>
                        setState(() => _severity = sel ? sev : null),
                  ),
                ),
              const VerticalDivider(),
              for (final cat in categories)
                Padding(
                  padding: const EdgeInsets.only(left: 8, top: 6, bottom: 6),
                  child: FilterChip(
                    label: Text(cat),
                    selected: _category == cat,
                    onSelected: (sel) =>
                        setState(() => _category = sel ? cat : null),
                  ),
                ),
            ],
          ),
        ),
        Padding(
          padding: const EdgeInsets.symmetric(horizontal: 16),
          child: Align(
            alignment: Alignment.centerLeft,
            child: Text('${filtered.length} of ${widget.findings.length} issues',
                style: Theme.of(context).textTheme.bodySmall),
          ),
        ),
        Expanded(
          child: filtered.isEmpty
              ? const Center(child: Text('No issues match the filters'))
              : ListView.builder(
                  padding: const EdgeInsets.all(8),
                  itemCount: filtered.length,
                  itemBuilder: (context, i) => _FindingTile(finding: filtered[i]),
                ),
        ),
      ],
    );
  }
}

class _FindingTile extends StatelessWidget {
  final Finding finding;
  const _FindingTile({required this.finding});

  Color get _severityColor => switch (finding.severity) {
        'critical' => Colors.red.shade400,
        'high' => Colors.deepOrange.shade400,
        'medium' => Colors.orange.shade400,
        'low' => Colors.yellow.shade700,
        _ => Colors.blueGrey.shade400,
      };

  @override
  Widget build(BuildContext context) {
    return Card(
      margin: const EdgeInsets.symmetric(horizontal: 8, vertical: 4),
      child: ExpansionTile(
        leading: Container(
          width: 10,
          height: 10,
          margin: const EdgeInsets.only(top: 6),
          decoration:
              BoxDecoration(color: _severityColor, shape: BoxShape.circle),
        ),
        title: Text(finding.title,
            maxLines: 2, overflow: TextOverflow.ellipsis),
        subtitle: Text(
          '${finding.file}${finding.line != null ? ":${finding.line}" : ""}'
          ' · ${finding.severity} · ${finding.category}',
          style: Theme.of(context).textTheme.bodySmall,
          maxLines: 1,
          overflow: TextOverflow.ellipsis,
        ),
        childrenPadding: const EdgeInsets.fromLTRB(16, 0, 16, 16),
        expandedCrossAxisAlignment: CrossAxisAlignment.start,
        children: [
          Text(finding.description),
          if (finding.suggestion != null &&
              finding.suggestion!.isNotEmpty) ...[
            const SizedBox(height: 8),
            Container(
              width: double.infinity,
              padding: const EdgeInsets.all(12),
              decoration: BoxDecoration(
                color: Theme.of(context)
                    .colorScheme
                    .primaryContainer
                    .withValues(alpha: 0.4),
                borderRadius: BorderRadius.circular(8),
              ),
              child: Column(
                crossAxisAlignment: CrossAxisAlignment.start,
                children: [
                  Text('Suggestion',
                      style: Theme.of(context)
                          .textTheme
                          .labelMedium
                          ?.copyWith(fontWeight: FontWeight.bold)),
                  const SizedBox(height: 4),
                  Text(finding.suggestion!),
                ],
              ),
            ),
          ],
        ],
      ),
    );
  }
}
