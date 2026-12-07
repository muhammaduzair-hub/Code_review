import 'dart:convert';
import 'dart:io' show File;
import 'dart:typed_data';

import 'package:file_picker/file_picker.dart';
import 'package:flutter/foundation.dart' show kIsWeb;
import 'package:flutter/material.dart';

import '../api_client.dart';
import '../models.dart';
import 'progress_screen.dart';
import 'result_screen.dart';

class HomeScreen extends StatefulWidget {
  final ApiClient api;
  const HomeScreen({super.key, required this.api});

  @override
  State<HomeScreen> createState() => _HomeScreenState();
}

class _HomeScreenState extends State<HomeScreen> {
  final _formKey = GlobalKey<FormState>();
  final _urlController = TextEditingController();
  final _branchController = TextEditingController();
  final _tokenController = TextEditingController();
  bool _obscureToken = true;
  bool _submitting = false;

  String? _rulesFileName;
  String? _rulesPdfBase64;

  List<ReviewHistoryItem> _history = [];
  bool _loadingHistory = true;

  @override
  void initState() {
    super.initState();
    _loadHistory();
  }

  @override
  void dispose() {
    _urlController.dispose();
    _branchController.dispose();
    _tokenController.dispose();
    super.dispose();
  }

  Future<void> _loadHistory() async {
    setState(() => _loadingHistory = true);
    try {
      final items = await widget.api.getHistory();
      if (mounted) setState(() => _history = items);
    } catch (_) {
      // Backend may be offline; history stays empty.
    } finally {
      if (mounted) setState(() => _loadingHistory = false);
    }
  }

  Future<void> _pickRulesPdf() async {
    final result = await FilePicker.pickFiles(
      type: FileType.custom,
      allowedExtensions: ['pdf'],
      withData: true,
    );
    final file = result?.files.firstOrNull;
    if (file == null) return;
    // withData is unsupported on macOS — fall back to reading from path.
    Uint8List? bytes = file.bytes;
    if (bytes == null && !kIsWeb && file.path != null) {
      bytes = await File(file.path!).readAsBytes();
    }
    if (bytes == null) return;
    if (bytes.length > 10 * 1024 * 1024) {
      if (mounted) {
        ScaffoldMessenger.of(context).showSnackBar(
            const SnackBar(content: Text('Rules PDF must be under 10 MB')));
      }
      return;
    }
    final encoded = base64Encode(bytes);
    setState(() {
      _rulesFileName = file.name;
      _rulesPdfBase64 = encoded;
    });
  }

  void _clearRulesPdf() {
    setState(() {
      _rulesFileName = null;
      _rulesPdfBase64 = null;
    });
  }

  Future<void> _submit() async {
    if (!_formKey.currentState!.validate()) return;
    setState(() => _submitting = true);
    try {
      final reviewId = await widget.api.submitReview(
        repositoryUrl: _urlController.text.trim(),
        branch: _branchController.text.trim(),
        accessToken: _tokenController.text.trim(),
        rulesPdfBase64: _rulesPdfBase64,
      );
      _tokenController.clear(); // never keep the token around
      if (!mounted) return;
      await Navigator.of(context).push(MaterialPageRoute(
        builder: (_) => ProgressScreen(api: widget.api, reviewId: reviewId),
      ));
      _loadHistory();
    } catch (e) {
      if (mounted) {
        ScaffoldMessenger.of(context)
            .showSnackBar(SnackBar(content: Text('Failed to start review: $e')));
      }
    } finally {
      if (mounted) setState(() => _submitting = false);
    }
  }

  Future<void> _openHistoryItem(ReviewHistoryItem item) async {
    if (item.status == 'completed' || item.status == 'failed') {
      await Navigator.of(context).push(MaterialPageRoute(
        builder: (_) => ResultScreen(api: widget.api, reviewId: item.reviewId),
      ));
    } else {
      await Navigator.of(context).push(MaterialPageRoute(
        builder: (_) => ProgressScreen(api: widget.api, reviewId: item.reviewId),
      ));
    }
    _loadHistory();
  }

  Future<void> _deleteHistoryItem(ReviewHistoryItem item) async {
    try {
      await widget.api.deleteReview(item.reviewId);
      _loadHistory();
    } catch (e) {
      if (mounted) {
        ScaffoldMessenger.of(context)
            .showSnackBar(SnackBar(content: Text('Delete failed: $e')));
      }
    }
  }

  @override
  Widget build(BuildContext context) {
    return Scaffold(
      appBar: AppBar(
        title: const Text('AI Repository Code Review'),
        actions: [
          IconButton(
            icon: const Icon(Icons.refresh),
            onPressed: _loadHistory,
            tooltip: 'Refresh history',
          ),
        ],
      ),
      body: RefreshIndicator(
        onRefresh: _loadHistory,
        child: ListView(
          padding: const EdgeInsets.all(16),
          children: [
            _buildForm(),
            const SizedBox(height: 24),
            Text('Review History',
                style: Theme.of(context).textTheme.titleLarge),
            const SizedBox(height: 8),
            if (_loadingHistory)
              const Center(
                  child: Padding(
                padding: EdgeInsets.all(24),
                child: CircularProgressIndicator(),
              ))
            else if (_history.isEmpty)
              const Padding(
                padding: EdgeInsets.all(24),
                child: Center(child: Text('No reviews yet')),
              )
            else
              ..._history.map(_buildHistoryTile),
          ],
        ),
      ),
    );
  }

  Widget _buildForm() {
    return Card(
      child: Padding(
        padding: const EdgeInsets.all(16),
        child: Form(
          key: _formKey,
          child: Column(
            crossAxisAlignment: CrossAxisAlignment.stretch,
            children: [
              TextFormField(
                controller: _urlController,
                decoration: const InputDecoration(
                  labelText: 'Repository URL',
                  hintText: 'https://github.com/user/project',
                  prefixIcon: Icon(Icons.link),
                  border: OutlineInputBorder(),
                ),
                keyboardType: TextInputType.url,
                validator: (v) {
                  final value = (v ?? '').trim();
                  if (value.isEmpty) return 'Repository URL is required';
                  final uri = Uri.tryParse(value);
                  if (uri == null || !uri.hasScheme || uri.host.isEmpty) {
                    return 'Enter a valid URL';
                  }
                  return null;
                },
              ),
              const SizedBox(height: 12),
              TextFormField(
                controller: _branchController,
                decoration: const InputDecoration(
                  labelText: 'Branch (optional)',
                  hintText: 'main',
                  prefixIcon: Icon(Icons.call_split),
                  border: OutlineInputBorder(),
                ),
              ),
              const SizedBox(height: 12),
              TextFormField(
                controller: _tokenController,
                obscureText: _obscureToken,
                decoration: InputDecoration(
                  labelText: 'Access Token (optional, for private repos)',
                  prefixIcon: const Icon(Icons.key),
                  border: const OutlineInputBorder(),
                  suffixIcon: IconButton(
                    icon: Icon(_obscureToken
                        ? Icons.visibility
                        : Icons.visibility_off),
                    onPressed: () =>
                        setState(() => _obscureToken = !_obscureToken),
                  ),
                ),
              ),
              const SizedBox(height: 12),
              if (_rulesFileName == null)
                OutlinedButton.icon(
                  onPressed: _pickRulesPdf,
                  icon: const Icon(Icons.picture_as_pdf),
                  label: const Text('Attach Review Rules PDF (optional)'),
                )
              else
                Chip(
                  avatar: const Icon(Icons.picture_as_pdf, size: 18),
                  label: Text(_rulesFileName!,
                      maxLines: 1, overflow: TextOverflow.ellipsis),
                  onDeleted: _clearRulesPdf,
                ),
              const SizedBox(height: 16),
              FilledButton.icon(
                onPressed: _submitting ? null : _submit,
                icon: _submitting
                    ? const SizedBox(
                        width: 18,
                        height: 18,
                        child: CircularProgressIndicator(strokeWidth: 2),
                      )
                    : const Icon(Icons.rate_review),
                label: Text(_submitting ? 'Starting…' : 'Review Repository'),
              ),
            ],
          ),
        ),
      ),
    );
  }

  Widget _buildHistoryTile(ReviewHistoryItem item) {
    final theme = Theme.of(context);
    final statusColor = switch (item.status) {
      'completed' => Colors.green,
      'failed' => Colors.red,
      _ => Colors.orange,
    };
    return Card(
      child: ListTile(
        leading: item.overallScore != null
            ? CircleAvatar(
                backgroundColor: _scoreColor(item.overallScore!),
                child: Text('${item.overallScore}',
                    style: const TextStyle(
                        fontSize: 13, fontWeight: FontWeight.bold)),
              )
            : Icon(Icons.folder_open, color: statusColor),
        title: Text(
          item.repositoryUrl.replaceFirst(RegExp(r'^https?://'), ''),
          maxLines: 1,
          overflow: TextOverflow.ellipsis,
        ),
        subtitle: Text(
          '${item.branch ?? 'default branch'} · ${item.status} · '
          '${item.createdAt.split('T').first}',
          style: theme.textTheme.bodySmall,
        ),
        trailing: IconButton(
          icon: const Icon(Icons.delete_outline),
          onPressed: () => _deleteHistoryItem(item),
        ),
        onTap: () => _openHistoryItem(item),
      ),
    );
  }

  Color _scoreColor(int score) {
    if (score >= 80) return Colors.green.shade700;
    if (score >= 60) return Colors.orange.shade800;
    return Colors.red.shade700;
  }
}
