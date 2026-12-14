import React from 'react'
import ReactDOM from 'react-dom/client'
import App from './App'
import AdminReview from './AdminReview'
import Archive from './Archive'
import './styles.css'

// No router dependency for these extra pages - just branch on the path,
// same as the existing /admin check.
const path = window.location.pathname.replace(/\/+$/, '')
const isAdmin = path === '/admin'
const isArchive = path === '/archive'

ReactDOM.createRoot(document.getElementById('root')!).render(
  <React.StrictMode>
    {isAdmin ? <AdminReview /> : isArchive ? <Archive /> : <App />}
  </React.StrictMode>
)
