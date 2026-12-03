import { BrowserRouter as Router, Routes, Route, Navigate } from 'react-router-dom'
import Navbar from './components/Navbar'
import Home from './pages/Home'
import ResultPage from './pages/ResultPage'
import HistoryPage from './pages/HistoryPage'
import ModelsPage from './pages/ModelsPage'
import LoginPage from './pages/LoginPage'
import RegisterPage from './pages/RegisterPage'
import { getAuthToken } from './services/api'

function ProtectedRoute({ children }) {
  if (!getAuthToken()) {
    return <Navigate to="/login" replace />
  }
  return children
}

export default function App() {
  return (
    <Router>
      <div className="min-h-screen bg-slate-50">
        <Navbar />
        <main className="max-w-5xl mx-auto px-4 py-8">
          <Routes>
            <Route path="/login"    element={<LoginPage />} />
            <Route path="/register" element={<RegisterPage />} />
            <Route path="/"         element={<ProtectedRoute><Home /></ProtectedRoute>} />
            <Route path="/result"   element={<ProtectedRoute><ResultPage /></ProtectedRoute>} />
            <Route path="/history"  element={<ProtectedRoute><HistoryPage /></ProtectedRoute>} />
            <Route path="/models"   element={<ModelsPage />} />
          </Routes>
        </main>
      </div>
    </Router>
  )
}
