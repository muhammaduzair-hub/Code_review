/// HTTP client for the review backend.
library;

import 'dart:convert';

import 'package:http/http.dart' as http;

import 'models.dart';

class ApiException implements Exception {
  final int statusCode;
  final String message;
  ApiException(this.statusCode, this.message);

  @override
  String toString() => 'API error $statusCode: $message';
}

class ApiClient {
  final String baseUrl;
  final http.Client _client;

  ApiClient({this.baseUrl = 'http://localhost:8000', http.Client? client})
      : _client = client ?? http.Client();

  Uri _uri(String path) => Uri.parse('$baseUrl$path');

  Never _fail(http.Response r) => throw ApiException(r.statusCode, r.body);

  Future<String> submitReview({
    required String repositoryUrl,
    String? branch,
    String? accessToken,
    String? rulesPdfBase64,
  }) async {
    final r = await _client.post(
      _uri('/review/repository'),
      headers: {'content-type': 'application/json'},
      body: jsonEncode({
        'repository_url': repositoryUrl,
        if (branch != null && branch.isNotEmpty) 'branch': branch,
        if (accessToken != null && accessToken.isNotEmpty)
          'access_token': accessToken,
        if (rulesPdfBase64 != null && rulesPdfBase64.isNotEmpty)
          'rules_pdf_base64': rulesPdfBase64,
      }),
    );
    if (r.statusCode != 202) _fail(r);
    return (jsonDecode(r.body) as Map<String, dynamic>)['review_id'] as String;
  }

  Future<ReviewStatusInfo> getStatus(String reviewId) async {
    final r = await _client.get(_uri('/review/status/$reviewId'));
    if (r.statusCode != 200) _fail(r);
    return ReviewStatusInfo.fromJson(
        jsonDecode(r.body) as Map<String, dynamic>);
  }

  Future<ReviewResult> getResult(String reviewId) async {
    final r = await _client.get(_uri('/review/repository/$reviewId'));
    if (r.statusCode != 200) _fail(r);
    return ReviewResult.fromJson(jsonDecode(r.body) as Map<String, dynamic>);
  }

  Future<List<ReviewHistoryItem>> getHistory() async {
    final r = await _client.get(_uri('/review/history'));
    if (r.statusCode != 200) _fail(r);
    return (jsonDecode(r.body) as List<dynamic>)
        .map((e) => ReviewHistoryItem.fromJson(e as Map<String, dynamic>))
        .toList();
  }

  Future<void> deleteReview(String reviewId) async {
    final r = await _client.delete(_uri('/review/$reviewId'));
    if (r.statusCode != 204) _fail(r);
  }
}
