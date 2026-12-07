import 'dart:async';

import 'package:flutter/material.dart';

import '../api_client.dart';
import '../models.dart';
import 'result_screen.dart';

const _stages = <(String, String)>[
  ('queued', 'Queued'),
  ('cloning_repository', 'Cloning Repository'),
  ('detecting_languages', 'Detecting Languages'),
  ('analyzing_project', 'Analyzing Project'),
  ('reviewing_files', 'Reviewing Files'),
  ('generating_report', 'Generating Report'),
  ('completed', 'Completed'),
];

class ProgressScreen extends StatefulWidget {
  final ApiClient api;
  final String reviewId;
  const ProgressScreen({super.key, required this.api, required this.reviewId});

  @override
  State<ProgressScreen> createState() => _ProgressScreenState();
}

class _ProgressScreenState extends State<ProgressScreen> {
  Timer? _timer;
  ReviewStatusInfo? _status;
  String? _pollError;
  final _startedAt = DateTime.now();

  @override
  void initState() {
    super.initState();
    _poll();
    _timer = Timer.periodic(const Duration(seconds: 2), (_) => _poll());
  }

  @override
  void dispose() {
    _timer?.cancel();
    super.dispose();
  }

  Future<void> _poll() async {
    try {
      final status = await widget.api.getStatus(widget.reviewId);
      if (!mounted) return;
      setState(() {
        _status = status;
        _pollError = null;
      });
      if (status.isTerminal) {
        _timer?.cancel();
        if (status.status == 'completed') {
          await Future.delayed(const Duration(milliseconds: 600));
          if (mounted) {
            Navigator.of(context).pushReplacement(MaterialPageRoute(
              builder: (_) =>
                  ResultScreen(api: widget.api, reviewId: widget.reviewId),
            ));
          }
        }
      }
    } catch (e) {
      if (mounted) setState(() => _pollError = e.toString());
    }
  }

  String? _estimatedRemaining() {
    final s = _status;
    if (s == null || s.progress <= 0.05 || s.isTerminal) return null;
    final elapsed = DateTime.now().difference(_startedAt).inSeconds;
    final remaining = (elapsed / s.progress * (1 - s.progress)).round();
    if (remaining <= 0) return null;
    if (remaining < 60) return '~$remaining s remaining';
    return '~${(remaining / 60).ceil()} min remaining';
  }

  @override
  Widget build(BuildContext context) {
    final status = _status;
    final currentIndex = status == null
        ? 0
        : _stages.indexWhere((s) => s.$1 == status.status);
    final failed = status?.status == 'failed';

    return Scaffold(
      appBar: AppBar(title: const Text('Review in Progress')),
      body: Padding(
        padding: const EdgeInsets.all(24),
        child: Column(
          crossAxisAlignment: CrossAxisAlignment.stretch,
          children: [
            LinearProgressIndicator(
              value: status?.progress,
              minHeight: 8,
              borderRadius: BorderRadius.circular(4),
            ),
            const SizedBox(height: 8),
            Row(
              mainAxisAlignment: MainAxisAlignment.spaceBetween,
              children: [
                Text(status == null
                    ? 'Connecting…'
                    : '${(status.progress * 100).round()}%'),
                if (_estimatedRemaining() != null)
                  Text(_estimatedRemaining()!,
                      style: Theme.of(context).textTheme.bodySmall),
              ],
            ),
            const SizedBox(height: 24),
            Expanded(
              child: ListView.builder(
                itemCount: _stages.length,
                itemBuilder: (context, i) {
                  final (key, label) = _stages[i];
                  final isDone = currentIndex > i ||
                      (status?.status == 'completed' && key == 'completed');
                  final isCurrent = currentIndex == i && !isDone;
                  return ListTile(
                    leading: isDone
                        ? const Icon(Icons.check_circle, color: Colors.green)
                        : isCurrent
                            ? (failed
                                ? const Icon(Icons.error, color: Colors.red)
                                : const SizedBox(
                                    width: 24,
                                    height: 24,
                                    child: CircularProgressIndicator(
                                        strokeWidth: 2.5),
                                  ))
                            : const Icon(Icons.radio_button_unchecked),
                    title: Text(label),
                    subtitle: isCurrent && (status?.detail.isNotEmpty ?? false)
                        ? Text(status!.detail)
                        : null,
                  );
                },
              ),
            ),
            if (failed) ...[
              Card(
                color: Theme.of(context).colorScheme.errorContainer,
                child: Padding(
                  padding: const EdgeInsets.all(16),
                  child: Column(
                    crossAxisAlignment: CrossAxisAlignment.start,
                    children: [
                      Text('Review failed',
                          style: TextStyle(
                              fontWeight: FontWeight.bold,
                              color: Theme.of(context)
                                  .colorScheme
                                  .onErrorContainer)),
                      const SizedBox(height: 4),
                      Text(status?.error ?? 'Unknown error',
                          style: TextStyle(
                              color: Theme.of(context)
                                  .colorScheme
                                  .onErrorContainer)),
                    ],
                  ),
                ),
              ),
              const SizedBox(height: 12),
              OutlinedButton(
                onPressed: () => Navigator.of(context).pop(),
                child: const Text('Back'),
              ),
            ],
            if (_pollError != null)
              Padding(
                padding: const EdgeInsets.only(top: 8),
                child: Text('Connection issue: $_pollError',
                    style: TextStyle(
                        color: Theme.of(context).colorScheme.error,
                        fontSize: 12)),
              ),
          ],
        ),
      ),
    );
  }
}
