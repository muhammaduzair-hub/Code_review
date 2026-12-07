import 'package:flutter/material.dart';

import 'api_client.dart';
import 'screens/home_screen.dart';

void main() {
  runApp(const CodeReviewApp());
}

class CodeReviewApp extends StatelessWidget {
  const CodeReviewApp({super.key});

  @override
  Widget build(BuildContext context) {
    final api = ApiClient(
      baseUrl: const String.fromEnvironment(
        'API_BASE_URL',
        defaultValue: 'http://localhost:8000',
      ),
    );
    return MaterialApp(
      title: 'AI Code Review',
      debugShowCheckedModeBanner: false,
      theme: ThemeData(
        colorScheme: ColorScheme.fromSeed(
          seedColor: const Color(0xFF4A5FC1),
          brightness: Brightness.dark,
        ),
        useMaterial3: true,
      ),
      home: HomeScreen(api: api),
    );
  }
}
